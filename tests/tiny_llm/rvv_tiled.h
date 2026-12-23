#ifndef TINY_RVV_TILED_H
#define TINY_RVV_TILED_H
#include <stdint.h>
#include <stddef.h>

/* ============================================================
 * Backend 1: Optimized 2-Row Tiled Standard RVV 1.0 GEMV
 * ============================================================ */
static void gemv_rvv_tiled(const int8_t *W, const int8_t *x, int32_t *y, size_t M, size_t K) {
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
            "vsetivli zero, 8, e8, mf2, ta, ma\n\t"
            "vle8.v   v1, (%[px])\n\t"
            "addi     t0, %[px], 8\n\t"
            "vle8.v   v2, (t0)\n\t"
            "vle8.v   v3, (%[w0])\n\t"
            "addi     t1, %[w0], 8\n\t"
            "vle8.v   v4, (t1)\n\t"
            "vle8.v   v5, (%[w1])\n\t"
            "addi     t2, %[w1], 8\n\t"
            "vle8.v   v6, (t2)\n\t"
            "addi     %[px], %[px], 16\n\t"
            "addi     %[w0], %[w0], 16\n\t"
            "addi     %[w1], %[w1], 16\n\t"
            "vwmul.vv v8,  v1, v3\n\t"
            "vwmul.vv v9,  v2, v4\n\t"
            "vwmul.vv v10, v1, v5\n\t"
            "vwmul.vv v11, v2, v6\n\t"
            "vsetivli zero, 8, e16, m1, ta, ma\n\t"
            "vwredsum.vs v25, v8,  v24\n\t"
            "vwredsum.vs v27, v10, v26\n\t"
            "vwredsum.vs v24, v9,  v25\n\t"
            "vwredsum.vs v26, v11, v27\n\t"
            "addi     %[n], %[n], -1\n\t"
            "bnez     %[n], 1b\n\t"
            "vsetivli zero, 1, e32, m1, ta, ma\n\t"
            "vmv.x.s  %[r0], v24\n\t"
            "vmv.x.s  %[r1], v26\n\t"
            : [w0] "+r"(w0), [w1] "+r"(w1), [px] "+r"(px), [n] "+r"(n16),
              [r0] "=r"(r0), [r1] "=r"(r1)
            :
            : "t0", "t1", "t2",
              "v1", "v2", "v3", "v4", "v5", "v6",
              "v8", "v9", "v10", "v11", "v24", "v25", "v26", "v27", "memory"
        );
        y[m]     = r0;
        y[m + 1] = r1;
    }
}

#endif
