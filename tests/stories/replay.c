#include <klib.h>
#include "../tiny_llm/projection.h"
#include "../tiny_llm/rvv_wide.h"

struct projection {
    size_t rows, cols;
    const int8_t *w, *x;
    const int32_t *ref;
};
#include "step.inc"

typedef void (*kernel)(const int8_t *, const int8_t *, int32_t *, size_t);
static const struct backend {
    const char *name;
    kernel k64, k128;
} backends[] = {
    {"RVV_WIDE",  cie_rvv64,         cie_rvv128},
    {"VDOTACC_8", cie_project64,     cie_reuse128},
    {"VDOT16ACC", cie_project64_v16, cie_reuse128_v16}
};
enum { N_BACKENDS = sizeof(backends) / sizeof(backends[0]) };

static int32_t output[512] __attribute__((aligned(64)));
static int32_t tail[64] __attribute__((aligned(64)));

static void project(const struct projection *p, const struct backend *b) {
    if (p->cols == 64) {
        b->k64(p->w, p->x, output, p->rows);
        return;
    }
    /* Only W2 uses two panels. Sum in INT32 before applying any scale. */
    b->k128(p->w, p->x, output, 64);
    b->k64(p->w + 64*128, p->x + 128, tail, 64);
    for (int i = 0; i < 64; ++i) output[i] += tail[i];
}

#ifdef __riscv
static void measure(int count) {
    uint64_t cycles[N_BACKENDS] = {0}, instret[N_BACKENDS] = {0};
    for (int b = 0; b < N_BACKENDS; ++b) {
        for (int n = 0; n < count; ++n) {
            uint64_t c0, i0, c1, i1;
            const struct projection *p = &cases[n];
            __asm__ volatile ("rdcycle %0\n\trdinstret %1" : "=r"(c0), "=r"(i0) :: "memory");
            project(p, &backends[b]);
            __asm__ volatile ("rdinstret %0\n\trdcycle %1" : "=r"(i1), "=r"(c1) :: "memory");
            cycles[b] += c1 - c0;
            instret[b] += i1 - i0;
        }
    }
    for (int b = 0; b < N_BACKENDS; ++b) {
        printf("REPLAY_BENCH_%s_CYCLES=%d\n", backends[b].name, (int)cycles[b]);
        printf("REPLAY_BENCH_%s_INSTRET=%d\n", backends[b].name, (int)instret[b]);
    }
}
#endif

int main(void) {
    xs_enable_vector();
    int count = sizeof(cases) / sizeof(cases[0]);
    if (count != 36) return 1;
    /* Validate every call and warm all paths before reading any counters. */
    for (int n = 0; n < count; ++n) {
        const struct projection *p = &cases[n];
        if (p->cols == 192) {
            if (p->rows != 64) return 1;
        } else if (p->cols != 64 || !p->rows || p->rows > 512 || p->rows % 8) {
            return 1;
        }
        for (int b = 0; b < N_BACKENDS; ++b) {
            for (size_t i = 0; i < p->rows; ++i) output[i] = 0x55555555;
            for (int i = 0; i < 64; ++i) tail[i] = 0x55555555;
            project(p, &backends[b]);
            for (size_t i = 0; i < p->rows; ++i) {
                if (output[i] != p->ref[i]) {
                    printf("STORIES_FAIL %d %d %d\n", n, b, (int)i);
                    return 1;
                }
            }
        }
    }
#ifdef __riscv
    measure(count);
#endif
    printf("STORIES_PROJECTIONS_PASS %d\n", count);
    return 0;
}
