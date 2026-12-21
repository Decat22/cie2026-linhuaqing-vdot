#include <klib.h>
#include "projection.h"

static int8_t w[8192] __attribute__((aligned(16)));
static int8_t x[128] __attribute__((aligned(16)));
static int32_t before[129], after[129];

static inline uint64_t ticks(void) {
    uint64_t t;
    __asm__ volatile("rdcycle %0" : "=r"(t) :: "memory");
    return t;
}

int main(void) {
    xs_enable_vector();
    for (int i = 0; i < 8192; i++) w[i] = (int8_t)(i * 13 + (i >> 6));
    for (int i = 0; i < 128; i++) x[i] = (int8_t)(i * 11 - 128);
    const int shapes[][2] = {{32,64}, {64,64}, {128,64}, {64,128}};
    for (int t = 0; t < 4; t++) {
        int m = shapes[t][0], k = shapes[t][1];
        before[m] = after[m] = 0x55555555;
        gemv_vdotacc_4row(w, x, before, m, k);
        gemv_projection(w, x, after, m, k);
        uint64_t a = ticks();
        gemv_vdotacc_4row(w, x, before, m, k);
        uint64_t b = ticks();
        gemv_projection(w, x, after, m, k);
        uint64_t c = ticks();
        if (before[m] != 0x55555555 || after[m] != 0x55555555) return 1;
        for (int r = 0; r < m; r++) {
            int32_t ref = 0;
            for (int j = 0; j < k; j++) ref += w[r*k+j] * x[j];
            if (before[r] != ref || after[r] != ref) {
                printf("PROJ_FAIL %d %d\n", t, r);
                return 1;
            }
        }
        printf("PROJ %d %d %d %d\n", m, k, (int)(b-a), (int)(c-b));
    }
    printf("PROJ_PASS\n");
    return 0;
}
