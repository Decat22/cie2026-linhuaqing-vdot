#include <klib.h>
#include "scores.h"
#include "../../sw/include/xs_vdot.h"

static int8_t query[64] __attribute__((aligned(16)));
static int8_t keys[512] __attribute__((aligned(16)));
static int32_t expected[32], out[34];

static inline uint64_t ticks(void) {
    uint64_t t;
    __asm__ volatile("rdcycle %0" : "=r"(t) :: "memory");
    return t;
}

#ifdef TEST_RVV_SCORES
#define SCORE_FN cie_rvv_attention_scores
#define DOT_FN xs_dot_i8_rvv
#define LABEL "RVV_QK"
#else
#define SCORE_FN cie_attention_scores
#define DOT_FN xs_dot_i8_vdotacc
#define LABEL "QK"
#endif

static void original(const int8_t *q, const int8_t *k, int32_t *y, size_t count) {
    for (int h = 0; h < 4; h++)
        for (size_t t = 0; t < count; t++)
            y[4*t+h] = DOT_FN(q+16*h, k+64*t+16*h, 16);
}

static int check(int n) {
    for (int i = 0; i < 34; i++) {
        int32_t value = i > 0 && i <= 4*n ? expected[i-1] : 0x55555555;
        if (out[i] != value) return 0;
    }
    return 1;
}

int main(void) {
    xs_enable_vector();
    for (int i = 0; i < 64; i++) query[i] = i < 16 ? -128 : (int8_t)(i*37-11);
    for (int i = 0; i < 512; i++)
        keys[i] = i < 16 ? -128 : i >= 64 && i < 80 ? 127 : (int8_t)(i*13+(i>>6));
    for (int i = 0; i < 32; i++)
        for (int j = 0; j < 16; j++)
            expected[i] += (int32_t)query[16*(i%4)+j] * keys[16*i+j];
    void (*fn[])(const int8_t *, const int8_t *, int32_t *, size_t) =
        {original, SCORE_FN};
    for (int n = 0; n <= 8; n++) {
        int cycles[2] = {0, 0};
        for (int s = -1; s < 4; s++) {
            for (int j = 0; j < 2; j++) {
                int k = (s & 1) ^ j;
                for (int i = 0; i < 34; i++) out[i] = 0x55555555;
                uint64_t start = ticks();
                fn[k](query, keys, out+1, n);
                uint64_t end = ticks();
                if (!check(n)) {
                    printf("SCORE_FAIL %d %d\n", n, k);
                    return 1;
                }
                if (s >= 0) cycles[k] += (int)(end-start);
            }
        }
        if (n > 0) printf(LABEL " %d %d %d\n", n, cycles[0], cycles[1]);
    }
    printf("SCORES_PASS\n");
    return 0;
}
