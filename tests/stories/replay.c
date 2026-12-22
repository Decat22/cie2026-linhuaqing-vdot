#include <klib.h>
#include "../tiny_llm/projection.h"
#include "../tiny_llm/rvv_wide.h"

struct projection {
    size_t rows, cols;
    const int8_t *w, *x;
    const int32_t *ref;
};
#include "step.inc"

static int32_t output[512] __attribute__((aligned(64)));
static int32_t tail[64] __attribute__((aligned(64)));

static void project(const struct projection *p, int fused) {
    void (*small)(const int8_t *, const int8_t *, int32_t *, size_t) =
        fused ? cie_project64 : cie_rvv64;
    if (p->cols == 64) {
        small(p->w, p->x, output, p->rows);
        return;
    }
    /* Only W2 uses two panels. Sum in INT32 before applying any scale. */
    if (fused) cie_reuse128(p->w, p->x, output, 64);
    else cie_rvv128(p->w, p->x, output, 64);
    small(p->w + 64*128, p->x + 128, tail, 64);
    for (int i = 0; i < 64; ++i) output[i] += tail[i];
}

int main(void) {
    xs_enable_vector();
    int count = sizeof(cases) / sizeof(cases[0]);
    if (count != 36) return 1;
    for (int n = 0; n < count; ++n) {
        const struct projection *p = &cases[n];
        if (p->cols == 192) {
            if (p->rows != 64) return 1;
        } else if (p->cols != 64 || !p->rows || p->rows > 512 || p->rows % 8) {
            return 1;
        }
        for (int b = 0; b < 2; ++b) {
            for (size_t i = 0; i < p->rows; ++i) output[i] = 0x55555555;
            for (int i = 0; i < 64; ++i) tail[i] = 0x55555555;
            project(p, b);
            for (size_t i = 0; i < p->rows; ++i) {
                if (output[i] != p->ref[i]) {
                    printf("STORIES_FAIL %d %d %d\n", n, b, (int)i);
                    return 1;
                }
            }
        }
    }
    printf("STORIES_PROJECTIONS_PASS %d\n", count);
    return 0;
}
