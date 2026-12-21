#include <klib.h>
#include "projection.h"

/* ============================================================
 * Backend 3: 4-Row Tiled Zero-SEW-Switch Fused vdot.vv + vdotacc.vv GEMV
 * ============================================================ */
static void gemv_vdotacc_4row(const int8_t *W, const int8_t *x, int32_t *y, size_t M, size_t K) {
    for (size_t m = 0; m < M; m += 4) {
        const int8_t *w0 = W + m * K;
        const int8_t *w1 = w0 + K;
        const int8_t *w2 = w1 + K;
        const int8_t *w3 = w2 + K;
        const int8_t *px = x;
        size_t n16 = K >> 4;
        int32_t r0, r1, r2, r3;
        __asm__ volatile (
            "vsetivli zero, 16, e8, m1, ta, ma\n\t"
            "vle8.v   v2,  (%[px])\n\t"
            "vle8.v   v8,  (%[w0])\n\t"
            "vle8.v   v10, (%[w1])\n\t"
            "vle8.v   v12, (%[w2])\n\t"
            "vle8.v   v14, (%[w3])\n\t"
            "addi     %[px], %[px], 16\n\t"
            "addi     %[w0], %[w0], 16\n\t"
            "addi     %[w1], %[w1], 16\n\t"
            "addi     %[w2], %[w2], 16\n\t"
            "addi     %[w3], %[w3], 16\n\t"
            "vslidedown.vi v3,  v2,  8\n\t"
            "vslidedown.vi v9,  v8,  8\n\t"
            "vslidedown.vi v11, v10, 8\n\t"
            "vslidedown.vi v13, v12, 8\n\t"
            "vslidedown.vi v15, v14, 8\n\t"
            XS_ASM_VDOT_VV(v24, v2, v8)
            XS_ASM_VDOT_VV(v26, v2, v10)
            XS_ASM_VDOT_VV(v28, v2, v12)
            XS_ASM_VDOT_VV(v30, v2, v14)
            XS_ASM_VDOT_VV(v25, v3, v9)
            XS_ASM_VDOT_VV(v27, v3, v11)
            XS_ASM_VDOT_VV(v29, v3, v13)
            XS_ASM_VDOT_VV(v31, v3, v15)
            "addi     %[n], %[n], -1\n\t"
            "beqz     %[n], 2f\n\t"
            "1:\n\t"
            "vle8.v   v2,  (%[px])\n\t"
            "vle8.v   v8,  (%[w0])\n\t"
            "vle8.v   v10, (%[w1])\n\t"
            "vle8.v   v12, (%[w2])\n\t"
            "vle8.v   v14, (%[w3])\n\t"
            "addi     %[px], %[px], 16\n\t"
            "addi     %[w0], %[w0], 16\n\t"
            "addi     %[w1], %[w1], 16\n\t"
            "addi     %[w2], %[w2], 16\n\t"
            "addi     %[w3], %[w3], 16\n\t"
            "vslidedown.vi v3,  v2,  8\n\t"
            "vslidedown.vi v9,  v8,  8\n\t"
            "vslidedown.vi v11, v10, 8\n\t"
            "vslidedown.vi v13, v12, 8\n\t"
            "vslidedown.vi v15, v14, 8\n\t"
            XS_ASM_VDOTACC_VV(v24, v2, v8)
            XS_ASM_VDOTACC_VV(v26, v2, v10)
            XS_ASM_VDOTACC_VV(v28, v2, v12)
            XS_ASM_VDOTACC_VV(v30, v2, v14)
            XS_ASM_VDOTACC_VV(v25, v3, v9)
            XS_ASM_VDOTACC_VV(v27, v3, v11)
            XS_ASM_VDOTACC_VV(v29, v3, v13)
            XS_ASM_VDOTACC_VV(v31, v3, v15)
            "addi     %[n], %[n], -1\n\t"
            "bnez     %[n], 1b\n\t"
            "2:\n\t"
            "vsetivli zero, 1, e32, m1, ta, ma\n\t"
            "vadd.vv  v24, v24, v25\n\t"
            "vadd.vv  v26, v26, v27\n\t"
            "vadd.vv  v28, v28, v29\n\t"
            "vadd.vv  v30, v30, v31\n\t"
            "vmv.x.s  %[r0], v24\n\t"
            "vmv.x.s  %[r1], v26\n\t"
            "vmv.x.s  %[r2], v28\n\t"
            "vmv.x.s  %[r3], v30\n\t"
            : [w0] "+r"(w0), [w1] "+r"(w1), [w2] "+r"(w2), [w3] "+r"(w3),
              [px] "+r"(px), [n] "+r"(n16),
              [r0] "=r"(r0), [r1] "=r"(r1), [r2] "=r"(r2), [r3] "=r"(r3)
            :
            : "v2", "v3", "v8", "v9", "v10", "v11", "v12", "v13", "v14", "v15",
              "v24", "v25", "v26", "v27", "v28", "v29", "v30", "v31", "memory"
        );
        y[m]     = r0;
        y[m + 1] = r1;
        y[m + 2] = r2;
        y[m + 3] = r3;
    }
}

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
