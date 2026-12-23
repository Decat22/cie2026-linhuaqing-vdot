#include <klib.h>
#include "../../sw/include/xs_vdot.h"
#include "post.h"

static int32_t gate[128] __attribute__((aligned(16)));
static int32_t up[128] __attribute__((aligned(16)));
static int16_t x[64] __attribute__((aligned(16)));
static int16_t residual[2][66];
static int8_t quant[2][66], hidden[2][130];
static uint64_t sum[2];
static uint32_t cycles[4][2];

static int check_embedding(void) {
    int8_t tok[64] __attribute__((aligned(16)));
    int8_t pos[64] __attribute__((aligned(16)));
    int16_t out[66];
    for (int i = 0; i < 64; ++i) {
        tok[i] = i == 0 ? -128 : i == 63 ? 127 : (int8_t)(i*19);
        pos[i] = i == 0 ? -128 : i == 63 ? 127 : (int8_t)(i*7-89);
        out[i+1] = 12345;
    }
    out[0] = out[65] = 12345;
    cie_emb_add64(tok, pos, out+1);
    for (int i = 0; i < 64; ++i)
        if (out[i+1] != tok[i] + pos[i]) return 1;
    return out[0] != 12345 || out[65] != 12345;
}

static inline uint64_t ticks(void) {
    uint64_t value;
    __asm__ volatile("rdcycle %0" : "=r"(value) :: "memory");
    return value;
}

static int32_t clamp(int32_t n, int bound) {
    return n >= bound ? bound - 1 : n < -bound ? -bound : n;
}

static void execute(int which, int sample) {
    for (int i = 0; i < 64; ++i) residual[which][i+1] = x[i];
    residual[which][0] = residual[which][65] = 12345;
    hidden[which][0] = hidden[which][129] = 91;
    quant[which][0] = quant[which][65] = 91;
    uint64_t a = ticks();
    if (which) cie_quant64(gate, quant[which]+1);
    else for (int i = 0; i < 64; i++) quant[0][i+1] = clamp(gate[i] >> 7, 128);
    uint64_t b = ticks();
    if (which) cie_gate128(gate, up, hidden[which]+1);
    else for (int i = 0; i < 128; i++) {
        int g = gate[i] >> 7;
        hidden[0][i+1] = clamp(((g < 0 ? 0 : g) * (up[i] >> 7)) >> 6, 128);
    }
    uint64_t c = ticks();
    if (which) cie_residual64(gate, residual[which]+1);
    else for (int i = 0; i < 64; i++)
        residual[0][i+1] = clamp(residual[0][i+1] + (gate[i] >> 7), 32768);
    uint64_t d = ticks();
    if (which) sum[which] = cie_sum_sq64(x);
    else {
        uint64_t total = 0;
        for (int i = 0; i < 64; i++) total += (uint32_t)(x[i]*x[i]);
        sum[0] = total;
    }
    uint64_t e = ticks();
    if (sample) {
        cycles[0][which] += b-a;
        cycles[1][which] += c-b;
        cycles[2][which] += d-c;
        cycles[3][which] += e-d;
    }
}

/* GCC may read vlenb in the prologue to allocate vector spill slots. */
static __attribute__((noinline)) int run_tests(void) {
    if (check_embedding()) return 1;
    for (int s = -1; s < 4; s++) {
        for (int j = 0; j < 128; j++) {
            gate[j] = ((j*15203+s*1837) & 1048575) - 524288;
            up[j] = ((j*75211-s*3917) & 1048575) - 524288;
            if (j < 64) x[j] = s == 0 ? -32768 : (int16_t)(j*6489 + s*555);
        }
        const int32_t boundaries[] = {-16385,-16384,-16383,-1,0,1,16255,16256,16383,16384};
        for (int j = 0; j < 10; j++) gate[j] = boundaries[j];
        execute(s & 1, s >= 0);
        execute(1-(s & 1), s >= 0);
        for (int i = 0; i < 66; i++)
            if (quant[0][i] != quant[1][i] || residual[0][i] != residual[1][i]) return 1;
        for (int i = 0; i < 130; i++)
            if (hidden[0][i] != hidden[1][i]) return 1;
        if (sum[0] != sum[1] || (s == 0 && sum[1] != (UINT64_C(1)<<36))) return 1;
    }
    for (int i = 0; i < 4; i++)
        printf("POST %d %d %d\n", i, (int)cycles[i][0], (int)cycles[i][1]);
    printf("POST_PASS\n");
    return 0;
}

int main(void) {
    xs_enable_vector();
    return run_tests();
}
