#include <klib.h>
#include "projection.h"
#include "rvv_wide.h"

typedef void (*kernel)(const int8_t *, const int8_t *, int32_t *, size_t);
static const kernel paths[2][2] = {
    {cie_rvv64, cie_project64}, {cie_rvv128, cie_reuse128}
};
static int8_t w[16 * 128] __attribute__((aligned(64)));
static int8_t x[128] __attribute__((aligned(64)));
static int32_t out[48] __attribute__((aligned(64)));
static uint32_t samples[2][8][2];

/* Both backends use the same indirect call site, output address and fences
 * against compiler motion. Leave hardware counters unfenced as in wide_test. */
__attribute__((noinline))
static uint64_t measure(kernel fn) {
    uint64_t start, end;
    __asm__ volatile("rdcycle %0" : "=r"(start) :: "memory");
    fn(w, x, out + 16, 16);
    __asm__ volatile("rdcycle %0" : "=r"(end) :: "memory");
    return end - start;
}

int main(void) {
    xs_enable_vector();
    for (int shape = 0; shape < 2; ++shape) {
        int k = 64 << shape;
        for (int i = 0; i < 16*k; ++i)
            w[i] = i < k ? -128 : i < 2*k ? 127 : (int8_t)(13*i + (i >> 6));
        int32_t ref[16];
        for (int t = -2; t < 8; ++t) {
            if (t <= -1) {
                for (int i = 0; i < k; ++i)
                    x[i] = t == -2 ? -128 : (int8_t)(23*i - 128);
                for (int r = 0; r < 16; ++r) {
                    ref[r] = 0;
                    for (int i = 0; i < k; ++i)
                        ref[r] += w[r*k+i] * x[i];
                }
            }
            for (int j = 0; j < 2; ++j) {
                int b = (t + 2 + j) & 1;
                for (int i = 0; i < 48; ++i) out[i] = 0x55555555;
                uint64_t elapsed = measure(paths[shape][b]);
                if (!elapsed || elapsed > 0x7fffffff) return 1;
                for (int i = 0; i < 48; ++i) {
                    int32_t expected = i >= 16 && i < 32 ? ref[i-16] : 0x55555555;
                    if (out[i] != expected) {
                        printf("PAIR_FAIL %d %d %d %d\n", k, t, b, i);
                        return 1;
                    }
                }
                if (t >= 0) samples[shape][t][b] = elapsed;
            }
        }
    }
    for (int s = 0; s < 2; ++s)
        for (int t = 0; t < 8; ++t)
            printf("PAIR %d %d %d %d\n", 64 << s, t,
                   (int)samples[s][t][0], (int)samples[s][t][1]);
    printf("PAIR_PASS\n");
    return 0;
}
