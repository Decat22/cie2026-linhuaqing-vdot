/* Compare every full-width projection path with signed scalar arithmetic.
 * Offset outputs by one element so both ends of each write are observable. */
#include <klib.h>
#include "projection.h"
#include "scores.h"

enum { MAX_ROWS = 128, HEADS = 4, TIME = 8, GUARD = 79 };
static int8_t w[MAX_ROWS*128] __attribute__((aligned(64)));
static int8_t up[MAX_ROWS*64] __attribute__((aligned(64)));
static int8_t x[128] __attribute__((aligned(64)));
_Static_assert(MAX_ROWS >= TIME * HEADS, "QK scratch capacity");
static int32_t raw[MAX_ROWS+2], expected[MAX_ROWS];
static int16_t res[MAX_ROWS+2];
static int8_t out[MAX_ROWS+2];

#define CHECK(expr) do { if (!(expr)) { \
    printf("VDOT16_FAIL line=%d\n", __LINE__); return 1; \
} } while (0)
#define MARK(a,n) do { \
    for (int i = 0; i < (n)+2; ++i) (a)[i] = GUARD; \
} while (0)
#define INTACT(a,n) ((a)[0] == GUARD && (a)[(n)+1] == GUARD)

static int dot(const int8_t *a, const int8_t *b, int k) {
    int sum = 0;
    for (int j = 0; j < k; ++j) sum += a[j] * b[j];
    return sum;
}

static int clamp(int value, int hi) {
    return value > hi ? hi : value < -hi-1 ? -hi-1 : value;
}

static int initial(int r) {
    return r == 0 ? 32767 : r == 1 ? -32768 : 13*r-128;
}

static void set_csr(unsigned long value) {
    __asm__ volatile ("csrw vcsr, %0" :: "r"(value) : "memory");
}

static unsigned long read_csr(void) {
    unsigned long value;
    __asm__ volatile ("csrr %0, vcsr" : "=r"(value) :: "memory");
    return value;
}

static int projections(int m, int k, int *gates) {
    MARK(res,m);
    for (int j = 0; j < k; ++j)
        x[j] = m == 8 ? -128 : j == 0 ? 1 : (int8_t)(37*j+61);
    for (int r = 0; r < m; ++r) {
        for (int j = 0; j < k; ++j) {
            /* Include extrema, small negative values, and distinct high halves. */
            w[r*k+j] = r == 0 ? -128 : r == 1 ? 127 :
                       r < 6 ? (j == 0 ? r-4 : 0) : (int8_t)(29*r+17*j+(j>>6));
            if (k == 64)
                up[r*k+j] = r == 0 ? 127 : (int8_t)(11*r-13*j);
        }
        expected[r] = dot(w+r*k, x, k);
        res[r+1] = initial(r);
    }

    MARK(raw,m);
    if (k == 64) cie_project64_v16(w, x, raw+1, m);
    else cie_reuse128_v16(w, x, raw+1, m);
    CHECK(INTACT(raw,m));
    for (int r = 0; r < m; ++r) CHECK(raw[r+1] == expected[r]);

    unsigned long saved = (k == 128 ? 4 : 0) | (m == 24 ? 3 : 0);
    set_csr(saved);
    if (k == 64) cie_project64_res_v16(w, x, res+1, m);
    else cie_reuse128_res_v16(w, x, res+1, m);
    CHECK(read_csr() == saved && INTACT(res,m));
    for (int r = 0; r < m; ++r)
        CHECK(res[r+1] == clamp(initial(r) + (expected[r] >> 7), 32767));
    if (k != 64) return 0;

    MARK(out,m);
    set_csr(saved);
    cie_project64_quant_v16(w, x, out+1, m);
    CHECK(read_csr() == saved && INTACT(out,m));
    for (int r = 0; r < m; ++r)
        CHECK(out[r+1] == clamp(expected[r] >> 7, 127));

    /* Sweep every four-row tail for the short panels. Also run complete
     * classifier, attention and FFN dimensions with guarded writes. */
    for (int n = (m == 8 || m == 24) ? 4 : m; n <= m; n += 4) {
        MARK(out,n);
        /* Exercise all rounding modes and both values of the sticky flag. */
        saved = ((n / 4) % 4) * 2 + (m == 8);
        set_csr(saved);
        cie_ffn_gate_up_v16(w, up, x, out+1, n);
        CHECK(read_csr() == saved && INTACT(out,n));
        for (int r = 0; r < n; ++r) {
            int g = expected[r] >> 7;
            int u = dot(up+64*r, x, 64) >> 7;
            CHECK(out[r+1] == clamp(g > 0 ? (g*u) >> 6 : 0, 127));
        }
        ++*gates;
    }
    return 0;
}

static __attribute__((noinline)) int run_tests(void) {
    static const int rows[] = {8, 16, 24, 32, 64, MAX_ROWS};
    int cases = 0, gates = 0;
    for (int k = 64; k <= 128; k *= 2) {
        for (size_t i = 0; i < sizeof(rows)/sizeof(rows[0]); ++i) {
            if (k == 128 && rows[i] > 64) continue;
            CHECK(!projections(rows[i],k,&gates));
            ++cases;
        }
    }
    for (int i = 0; i < TIME*64; ++i) w[i] = (int8_t)(i*7 + (i>>4));
    for (int n = 0; n <= TIME; ++n) {
        MARK(raw,n*HEADS);
        cie_attention_scores_v16(x, w, raw+1, n);
        CHECK(INTACT(raw,n*HEADS));
        for (int h = 0; h < n*HEADS; ++h)
            CHECK(raw[h+1] == dot(x+16*(h%HEADS), w+16*h, 16));
    }
    CHECK(cases == 11 && gates == 12);
    printf("VDOT16_PASS projections=%d gate=%d prefixes=%d\n", cases, gates, TIME+1);
    return 0;
}

int main(void) {
    xs_enable_vector();
    return run_tests();
}
