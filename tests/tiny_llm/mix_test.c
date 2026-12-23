#include <klib.h>
#include "../../sw/include/xs_vdot.h"
#include "fixed_point.h"
#include "mix.h"

static int8_t values[8][64] __attribute__((aligned(16)));
static int8_t out[2][48] __attribute__((aligned(16)));
static uint32_t weights[8];

static uint64_t ticks(void) {
    uint64_t value;
    __asm__ volatile("rdcycle %0" : "=r"(value) :: "memory");
    return value;
}

static uint64_t run(int vec, int head, int count, uint32_t total) {
    int8_t *dst = out[vec]+16;
    dst[-1] = dst[16] = 93;
    uint64_t start = ticks();
    if (vec) mix_head(&values[0][head*16], weights, count, dst, total);
    else {
        int64_t m = row_reciprocal(total);
        for (int d = 0; d < 16; ++d) {
            int n = 0;
            for (int t = 0; t < count; ++t)
                n += (int)weights[t] * values[t][head*16+d];
            dst[d] = row_quotient(n, m);
        }
    }
    return ticks()-start;
}

/* GCC may read vlenb in the prologue to allocate vector spill slots. */
static __attribute__((noinline)) int run_tests(void) {
    for (int t = 0; t < 8; ++t)
        for (int d = 0; d < 64; ++d)
            values[t][d] = d%16 == 0 ? -128 : d%16 == 1 ? 127 : (int8_t)(t*73+d*19);
    for (int count = 1; count <= 8; ++count) {
        uint32_t flat[8*4];
        int32_t inv[4];
        int8_t expected[64], mixed[96] __attribute__((aligned(64)));
        mixed[15] = mixed[80] = 93;
        uint64_t cycles[2] = {0};
        for (int h = 0; h < 4; ++h) {
            uint32_t total = 0;
            for (int t = 0; t < count; ++t) {
                weights[t] = h == 0 || t == count-1 ? 1024 : h == 1 ? 1 : (t*37+h*11);
                total += weights[t];
                flat[t*4+h] = weights[t];
            }
            inv[h] = scale_multiplier(total, 38);
            for (int k = 0; k < 2; ++k) {
                int vec = (h+k)&1;
                cycles[vec] += run(vec, h, count, total);
                if (out[vec][15] != 93 || out[vec][32] != 93) return 1;
            }
            for (int i = 0; i < 16; ++i) {
                int n = 0;
                for (int t = 0; t < count; ++t) n += (int)weights[t]*values[t][16*h+i];
                expected[16*h+i] = n/(int)total;
                if (out[0][16+i] != n/(int)total || out[1][16+i] != n/(int)total) return 1;
            }
        }
        cie_mix64(&values[0][0], flat, count, mixed+16, inv);
        if (mixed[15] != 93 || mixed[80] != 93) return 2;
        for (int i = 0; i < 64; ++i)
            if (mixed[16+i] != expected[i]) return 3;
        printf("MIX %d %d %d\n", count, (int)cycles[0], (int)cycles[1]);
    }
    printf("MIX_PASS\n");
    return 0;
}

int main(void) {
    xs_enable_vector();
    return run_tests();
}
