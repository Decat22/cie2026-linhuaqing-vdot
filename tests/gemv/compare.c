#include <stdint.h>
#include <klib.h>

typedef void kernel(const int8_t *, const int8_t *, int32_t *, uint64_t *, uint64_t *);
extern kernel cie_gemv_vdotacc, cie_gemv_tile4;
static int8_t w[1024] __attribute__((aligned(64)));
static int8_t x[64] __attribute__((aligned(64)));
static int32_t ref[16], y[18] __attribute__((aligned(16)));
#ifndef INPUT_SEED
#define INPUT_SEED 20261222
#endif
static uint32_t seed = INPUT_SEED;
static int8_t next_byte(void) {
    seed = seed * 1664525u + 1013904223u;
    return (int8_t)(seed >> 24);
}

int main(void) {
    __asm__ volatile ("csrs mstatus, %0" :: "r"(0x600UL) : "memory");
    kernel *fn[] = {cie_gemv_vdotacc, cie_gemv_tile4};
    uint64_t c[2][6], n[2][6];
    for (int i = 0; i < 64; i++) x[i] = next_byte();
    for (int r = 0; r < 16; r++) {
        for (int i = 0; i < 64; i++) {
            int8_t v = r == 0 ? -128 : r == 1 ? 127 : next_byte();
            w[64*r+i] = v;
            ref[r] += v * x[i];
        }
    }
    for (int s = -1; s < 6; s++) {
        for (int j = 0; j < 2; j++) {
            int k = (s & 1) ^ j;
            int idx = s < 0 ? 0 : s;
            for (int i = 0; i < 18; i++) y[i] = 0x55555555;
            fn[k](w, x, y+1, &c[k][idx], &n[k][idx]);
            if (y[0] != 0x55555555 || y[17] != 0x55555555) return 1;
            for (int r = 0; r < 16; r++)
                if (y[r+1] != ref[r]) {
                    printf("FAIL kernel=%d row=%d\n", k, r);
                    return 1;
                }
        }
    }
    for (int s = 0; s < 6; s++)
        printf("AB %d %d %d %d %d\n", s, (int)c[0][s], (int)c[1][s],
               (int)n[0][s], (int)n[1][s]);
    printf("AB_PASS\n");
    return 0;
}
