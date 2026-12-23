#ifndef TINY_DOT_TILED_H
#define TINY_DOT_TILED_H
#include "../../sw/include/xs_vdot.h"

/* ============================================================
 * Backend 2: 2-Row Tiled Custom vdot.vv GEMV (requires e32 vadd.vv per chunk)
 * ============================================================ */
static void gemv_vdot_only(const int8_t *W, const int8_t *x, int32_t *y, size_t M, size_t K) {
    for (size_t m = 0; m < M; m += 2) {
        if (m + 1 >= M || K < 16 || (K & 15u)) {
            for (size_t r = m; r < M && r < m + 2; ++r) {
                int32_t sum = 0;
                for (size_t k = 0; k < K; ++k)
                    sum += (int32_t)W[r * K + k] * (int32_t)x[k];
                y[r] = sum;
            }
            continue;
        }
        const int8_t *w0 = W + m * K;
        const int8_t *w1 = w0 + K;
        const int8_t *px = x;
        size_t n16 = K >> 4;
        int32_t r0, r1;
        __asm__ volatile (
            "vsetivli zero, 1, e32, m1, ta, ma\n\t"
            "vmv.v.i  v24, 0\n\t"
            "vmv.v.i  v26, 0\n\t"
            "1:\n\t"
            "vsetivli zero, 16, e8, m1, ta, ma\n\t"
            "vle8.v   v4,  (%[px])\n\t"
            "vle8.v   v8,  (%[w0])\n\t"
            "vle8.v   v10, (%[w1])\n\t"
            "addi     %[px], %[px], 16\n\t"
            "addi     %[w0], %[w0], 16\n\t"
            "addi     %[w1], %[w1], 16\n\t"
            "vslidedown.vi v5,  v4,  8\n\t"
            "vslidedown.vi v9,  v8,  8\n\t"
            "vslidedown.vi v11, v10, 8\n\t"
            XS_ASM_VDOT_VV(v12, v4, v8)
            XS_ASM_VDOT_VV(v14, v4, v10)
            XS_ASM_VDOT_VV(v13, v5, v9)
            XS_ASM_VDOT_VV(v15, v5, v11)
            "vsetivli zero, 1, e32, m1, ta, ma\n\t"
            "vadd.vv  v12, v12, v13\n\t"
            "vadd.vv  v14, v14, v15\n\t"
            "vadd.vv  v24, v24, v12\n\t"
            "vadd.vv  v26, v26, v14\n\t"
            "addi     %[n], %[n], -1\n\t"
            "bnez     %[n], 1b\n\t"
            "vmv.x.s  %[r0], v24\n\t"
            "vmv.x.s  %[r1], v26\n\t"
            : [w0] "+r"(w0), [w1] "+r"(w1), [px] "+r"(px), [n] "+r"(n16),
              [r0] "=r"(r0), [r1] "=r"(r1)
            :
            : "v4", "v5", "v8", "v9", "v10", "v11",
              "v12", "v13", "v14", "v15", "v24", "v26", "memory"
        );
        y[m]     = r0;
        y[m + 1] = r1;
    }
}

#endif
