#ifndef TINY_SCALAR4_H
#define TINY_SCALAR4_H
#include <stdint.h>
#include <stddef.h>

/* Fixed decoder shapes, M and K divisible by four. Reuse each activation
 * across four independent outputs and amortize loop control over four bytes. */
static void gemv_scalar4(const int8_t *w, const int8_t *x, int32_t *y,
                         size_t rows, size_t cols) {
    for (size_t r = 0; r < rows; r += 4) {
        const int8_t *w0 = w + r*cols;
        const int8_t *w1 = w0 + cols;
        const int8_t *w2 = w1 + cols;
        const int8_t *w3 = w2 + cols;
        int32_t a = 0, b = 0, c = 0, d = 0;
        for (size_t k = 0; k < cols; k += 4) {
#if defined(__GNUC__) && !defined(__clang__)
#pragma GCC unroll 4
#endif
            for (size_t i = k; i < k+4; ++i) {
                int32_t v = x[i];
                a += v * w0[i];
                b += v * w1[i];
                c += v * w2[i];
                d += v * w3[i];
            }
        }
        y[r] = a;
        y[r+1] = b;
        y[r+2] = c;
        y[r+3] = d;
    }
}
#endif
