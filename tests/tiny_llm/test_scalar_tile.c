#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#include "scalar_tile.h"

static uint32_t state = 0x20261219u;
static int8_t next_value(void) {
    state = state * 1664525u + 1013904223u;
    return (int8_t)(state >> 24);
}

int main(void) {
    const size_t rows[] = {SCALAR_TILE, 2 * SCALAR_TILE, 4 * SCALAR_TILE};
    const size_t cols[] = {64, 128};
    for (size_t m = 0; m < sizeof(rows) / sizeof(rows[0]); ++m) {
        for (size_t k = 0; k < sizeof(cols) / sizeof(cols[0]); ++k) {
            const size_t M = rows[m], K = cols[k];
            int8_t *w = malloc(M * K);
            int8_t *x = malloc(K);
            int32_t *got = malloc(M * sizeof(*got));
            int32_t *want = malloc(M * sizeof(*want));
            if (!w || !x || !got || !want) return 2;
            for (size_t i = 0; i < M * K; ++i) w[i] = next_value();
            for (size_t i = 0; i < K; ++i) x[i] = next_value();
            for (size_t r = 0; r < M; ++r) {
                int32_t sum = 0;
                for (size_t c = 0; c < K; ++c)
                    sum += (int32_t)w[r * K + c] * (int32_t)x[c];
                want[r] = sum;
            }
            gemv_scalar_tile(w, x, got, M, K);
            for (size_t r = 0; r < M; ++r) {
                if (got[r] != want[r]) {
                    fprintf(stderr, "tile=%d M=%zu K=%zu row=%zu got=%d want=%d\n",
                            SCALAR_TILE, M, K, r, got[r], want[r]);
                    return 1;
                }
            }
            free(w); free(x); free(got); free(want);
        }
    }
    return 0;
}
