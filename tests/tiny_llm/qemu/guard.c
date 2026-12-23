/* Place every panel, activation and output against an inaccessible page.
 * Even a discarded prefetch past the last legal row then faults. */
#include <klib.h>
#include "guard.h"
#include "../projection.h"
#include "../scores.h"

enum { N = 128 };
static struct {
    int8_t lower[PAGE], weights[4*PAGE], middle[PAGE], up[2*PAGE];
    int8_t upper[PAGE], x[PAGE], gap[PAGE];
    union {
        int8_t bytes[PAGE];
        int16_t half[PAGE/2];
        int32_t words[PAGE/4];
    } out;
    int8_t end[PAGE];
} arena __attribute__((aligned(PAGE)));

#define EDGE(array,count) \
    (arena.array + (left ? 0 : sizeof(arena.array)/sizeof(*arena.array)-(count)))

static int dot(const int8_t *w, const int8_t *x, int n) {
    int sum = 0;
    for (int j = 0; j < n; ++j) sum += w[j] * x[j];
    return sum;
}

static int clamp(int v, int hi) {
    return v > hi ? hi : v < -hi-1 ? -hi-1 : v;
}

static int projections(int left, int rows, int cols) {
    int8_t *w = EDGE(weights, rows * cols);
    int8_t *x = EDGE(x, cols);
    int32_t *y = EDGE(out.words, rows);
    int16_t *res = EDGE(out.half, rows);
    int8_t *out = EDGE(out.bytes, rows);
    int32_t expected[N];
    for (int j = 0; j < cols; ++j) x[j] = (int8_t)(j*37 + rows);
    for (int i = 0; i < rows; ++i) {
        for (int j = 0; j < cols; ++j)
            w[i*cols+j] = (int8_t)(i*29+j*17+(j>>6));
        expected[i] = dot(w+i*cols, x, cols);
    }
    if (cols == 64) cie_project64_v16(w, x, y, rows);
    else cie_reuse128_v16(w, x, y, rows);
    for (int i = 0; i < rows; ++i)
        if (y[i] != expected[i]) return 2;
    for (int i = 0; i < rows; ++i) res[i] = i % 2 ? 32767 : -32768;
    if (cols == 64) cie_project64_res_v16(w, x, res, rows);
    else cie_reuse128_res_v16(w, x, res, rows);
    for (int i = 0; i < rows; ++i)
        if (res[i] != clamp((i % 2 ? 32767 : -32768) + (expected[i] >> 7), 32767)) return 3;
    if (cols == 64) {
        cie_project64_quant_v16(w, x, out, rows);
        for (int i = 0; i < rows; ++i)
            if (out[i] != clamp(expected[i] >> 7, 127)) return 4;
    }
    return 0;
}

static int gates(int left, int rows) {
    int8_t *w = EDGE(weights, rows*64), *u = EDGE(up, rows*64);
    int8_t *x = EDGE(x, 64), *out = EDGE(out.bytes, rows);
    for (int j = 0; j < 64; ++j) x[j] = (int8_t)(j*7 - 81);
    for (int j = 0; j < rows*64; ++j) {
        w[j] = (int8_t)((j*73 + j/64) % 31 - 15);
        u[j] = (int8_t)((j*29 + j/64) % 37 - 18);
    }
    cie_ffn_gate_up_v16(w, u, x, out, rows);
    for (int i = 0; i < rows; ++i) {
        int gate = dot(w+i*64, x, 64) >> 7;
        int up = dot(u+i*64, x, 64) >> 7;
        if (out[i] != clamp(gate > 0 ? (gate*up) >> 6 : 0, 127)) return 5;
    }
    return 0;
}

int main(void) {
    xs_enable_vector();
    if (protect(arena.lower) || protect(arena.middle) || protect(arena.upper) ||
        protect(arena.gap) || protect(arena.end)) return 1;
    /* Zero rows must not touch even the activation or an output sentinel. */
    int8_t *bad = arena.lower;
    cie_project64_v16(bad, bad, (int32_t *)bad, 0);
    cie_project64_quant_v16(bad, bad, bad, 0);
    cie_project64_res_v16(bad, bad, (int16_t *)bad, 0);
    cie_reuse128_v16(bad, bad, (int32_t *)bad, 0);
    cie_reuse128_res_v16(bad, bad, (int16_t *)bad, 0);
    cie_ffn_gate_up_v16(bad, bad, bad, bad, 0);
    cie_attention_scores_v16(bad, bad, (int32_t *)bad, 0);
    for (int left = 0; left < 2; ++left) {
        for (int n = 4; n <= N; n += 4) {
            if (n % 8 == 0) {
                for (int k = 64; k <= 128; k *= 2) {
                    int rc = projections(left, n, k);
                    if (rc) return rc;
                }
            }
            int rc = gates(left, n);
            if (rc) return rc;
        }
        for (int n = 0; n <= 8; ++n) {
            int8_t *x = EDGE(x, 64), *keys = EDGE(weights, n*64);
            int32_t *out = EDGE(out.words, n*4);
            for (int i = 0; i < n*64; ++i) keys[i] = (int8_t)(i*37+(i>>4));
            cie_attention_scores_v16(x, keys, out, n);
            for (int i = 0; i < n*4; ++i)
                if (out[i] != dot(x+16*(i%4), keys+16*i, 16)) return 6;
        }
    }
    return 0;
}
