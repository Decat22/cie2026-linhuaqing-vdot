#include <stdint.h>
#include <klib.h>

/*
 * CIE2026 Finals — Edge LLM INT8 GEMV Benchmark (y = W * x)
 *
 * Dimensions:
 *   M = 16 output channels
 *   K = 64 input features (8 tiles x 8 signed INT8 elements per row)
 *   Total 8-element dot products per GEMV call = 16 * 8 = 128
 *
 * Compares three mathematically equivalent implementations:
 *   1. Scalar INT8 C reference (golden functional reference)
 *   2. Optimized RVV baseline (amortized vsetivli once per row:
 *      8x vwmul.vv + 8x vwredsum.vs)
 *   3. Custom vdot.vv (amortized vsetivli once per row:
 *      8x parallel vdot.vv + 7x tree vadd.vv in e32)
 */

#define GEMV_M 16
#define GEMV_K 64
#define SAMPLES 3

extern void cie_gemv_vdot(
    const int8_t *W,
    const int8_t *x,
    int32_t *y,
    uint64_t *cycles,
    uint64_t *instret
);

extern void cie_gemv_rvv_baseline(
    const int8_t *W,
    const int8_t *x,
    int32_t *y,
    uint64_t *cycles,
    uint64_t *instret
);

static int8_t W_mat[GEMV_M][GEMV_K] __attribute__((aligned(16)));
static int8_t x_vec[GEMV_K]         __attribute__((aligned(16)));

static int32_t y_ref[GEMV_M]        __attribute__((aligned(16)));
static int32_t y_base[GEMV_M]       __attribute__((aligned(16)));
static int32_t y_vdot[GEMV_M]       __attribute__((aligned(16)));

static uint64_t base_cycles[SAMPLES];
static uint64_t base_instret[SAMPLES];
static uint64_t vdot_cycles[SAMPLES];
static uint64_t vdot_instret[SAMPLES];

static void init_tensors(void)
{
    uint32_t state = 0x20261219u;
    for (int k = 0; k < GEMV_K; k++) {
        state = state * 1664525u + 1013904223u;
        x_vec[k] = (int8_t)((state >> 24) & 0xffu);
    }
    for (int m = 0; m < GEMV_M; m++) {
        for (int k = 0; k < GEMV_K; k++) {
            state = state * 1664525u + 1013904223u;
            W_mat[m][k] = (int8_t)((state >> 24) & 0xffu);
        }
    }
    /* Inject boundary rows to stress full signed INT8 dynamic range */
    for (int k = 0; k < GEMV_K; k++) {
        W_mat[0][k] = -128;
        W_mat[1][k] = (k & 1) ? 127 : -128;
    }
}

static void gemv_scalar_ref(
    const int8_t W[GEMV_M][GEMV_K],
    const int8_t x[GEMV_K],
    int32_t y[GEMV_M]
)
{
    for (int m = 0; m < GEMV_M; m++) {
        int32_t acc = 0;
        for (int k = 0; k < GEMV_K; k++) {
            acc += (int32_t)W[m][k] * (int32_t)x[k];
        }
        y[m] = acc;
    }
}

int main(void)
{
    int mismatch_base = 0;
    int mismatch_vdot = 0;
    uint64_t dummy_c = 0, dummy_i = 0;

    init_tensors();
    gemv_scalar_ref(W_mat, x_vec, y_ref);

    printf("===== CIE2026 Edge LLM INT8 GEMV Benchmark =====\n");
    printf("GEMV_M=%d\n", GEMV_M);
    printf("GEMV_K=%d\n", GEMV_K);
    printf("DOT8_OPS_PER_CALL=%d\n", GEMV_M * (GEMV_K / 8));
    printf("SAMPLES=%d\n", SAMPLES);

    /* Unmeasured warm-up */
    cie_gemv_rvv_baseline(&W_mat[0][0], x_vec, y_base, &dummy_c, &dummy_i);
    cie_gemv_vdot(&W_mat[0][0], x_vec, y_vdot, &dummy_c, &dummy_i);

    for (int s = 0; s < SAMPLES; s++) {
        cie_gemv_rvv_baseline(
            &W_mat[0][0], x_vec, y_base,
            &base_cycles[s], &base_instret[s]
        );
        cie_gemv_vdot(
            &W_mat[0][0], x_vec, y_vdot,
            &vdot_cycles[s], &vdot_instret[s]
        );
    }

    for (int m = 0; m < GEMV_M; m++) {
        if (y_base[m] != y_ref[m]) {
            mismatch_base++;
            printf("BASE_MISMATCH m=%d got=%d exp=%d\n", m, y_base[m], y_ref[m]);
        }
        if (y_vdot[m] != y_ref[m]) {
            mismatch_vdot++;
            printf("VDOT_MISMATCH m=%d got=%d exp=%d\n", m, y_vdot[m], y_ref[m]);
        }
    }

    for (int s = 0; s < SAMPLES; s++) {
        printf("SAMPLE_%d_GEMV_BASELINE_CYCLES=%d\n", s, (int)base_cycles[s]);
        printf("SAMPLE_%d_GEMV_BASELINE_INSTRET=%d\n", s, (int)base_instret[s]);
        printf("SAMPLE_%d_GEMV_VDOT_CYCLES=%d\n", s, (int)vdot_cycles[s]);
        printf("SAMPLE_%d_GEMV_VDOT_INSTRET=%d\n", s, (int)vdot_instret[s]);
    }

    printf("GEMV_MISMATCH_BASE=%d\n", mismatch_base);
    printf("GEMV_MISMATCH_VDOT=%d\n", mismatch_vdot);

    if (mismatch_base == 0 && mismatch_vdot == 0) {
        printf("GEMV_ALL_PASS\n");
        return 0;
    }

    printf("GEMV_FAIL\n");
    return 1;
}
