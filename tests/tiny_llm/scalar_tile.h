#ifndef TINY_SCALAR4_H
#define TINY_SCALAR4_H
#include <stdint.h>
#include <stddef.h>

/* Reuse each activation across a compile-time row tile. */
#ifndef SCALAR_TILE
#define SCALAR_TILE 4
#endif
#if SCALAR_TILE != 2 && SCALAR_TILE != 4 && SCALAR_TILE != 8
#error "SCALAR_TILE must be 2, 4, or 8"
#endif
static void gemv_scalar_tile(const int8_t *w, const int8_t *x, int32_t *y,
                             size_t rows, size_t cols) {
    for (size_t r = 0; r < rows; r += SCALAR_TILE) {
        int32_t acc[SCALAR_TILE] = {0};
        for (size_t k = 0; k < cols; k += 4) {
#if defined(__GNUC__) && !defined(__clang__)
#pragma GCC unroll 4
#endif
            for (size_t i = k; i < k+4; ++i) {
                int32_t v = x[i];
                for (size_t t = 0; t < SCALAR_TILE; ++t)
                    acc[t] += v * w[(r+t)*cols+i];
            }
        }
        for (size_t t = 0; t < SCALAR_TILE; ++t) y[r+t] = acc[t];
    }
}
#endif
