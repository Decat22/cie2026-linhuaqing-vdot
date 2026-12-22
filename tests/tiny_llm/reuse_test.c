#include <klib.h>
#include "projection.h"

/* VLEN 128, positive row count divisible by 16. */
extern void cie_reuse128(const int8_t *, const int8_t *, int32_t *, size_t);
static int8_t w[64*128] __attribute__((aligned(64)));
static int8_t x[128] __attribute__((aligned(64)));
static int32_t dst[2][80] __attribute__((aligned(64)));
static uint64_t ticks(void) {
    uint64_t t;
    __asm__ volatile("rdcycle %0" : "=r"(t) :: "memory");
    return t;
}
int main(void) {
    xs_enable_vector();
    uint32_t cycles[6][2];
    static int32_t ref[64];
    for (int i = 0; i < 128; ++i) x[i] = (int8_t)(i*73+5);
    for (int r = 0; r < 64; ++r) {
        for (int k = 0; k < 128; ++k) {
            int8_t v = (int8_t)(r*37+k*63+(r^k));
            w[128*r+k] = v;
            ref[r] += v*x[k];
        }
    }
    for (int t = -1; t < 6; ++t) {
        for (int j = 0; j < 2; ++j) {
            int b = (t+j)&1;
            int32_t *z = dst[b]+4;
            z[-1] = z[64] = 0x55555555;
            for (int i = 0; i < 64; ++i) z[i] = 0x55555555;
            uint64_t begin = ticks();
            if (b) cie_reuse128(w,x,z,64);
            else cie_project128(w,x,z,64);
            uint64_t end = ticks();
            if (t >= 0) cycles[t][b] = end-begin;
            if (z[-1] != 0x55555555 || z[64] != 0x55555555) return 1;
            for (int i = 0; i < 64; ++i) if (z[i] != ref[i]) return 1;
        }
    }
    for (int i = 0; i < 6; ++i)
        printf("REUSE %d %d %d\n", i, (int)cycles[i][0], (int)cycles[i][1]);
    printf("REUSE_PASS\n");
    return 0;
}
