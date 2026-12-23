#include <stdint.h>
#include <klib.h>

/*
 * CIE2026 Finals — Four-Tier Edge-LLM INT8 GEMV Benchmark (y = W * x)
 *
 * Dimensions:
 *   M = 16 output channels, K = 64 input features (128 x dot8 ops/call)
 *
 * Compares:
 *   1. Scalar INT8 C golden reference
 *   2. cie_gemv_rvv_naive : Direct tile-by-tile Phase-3 RVV baseline
 *   3. cie_gemv_rvv_tiled : 2-row register-tiled + pointer-staggered RVV baseline
 *   4. cie_gemv_vdot      : 128-bit load + VPermU/Vldu/VIMacU co-scheduled vdot.vv
 *   5. cie_gemv_schedule   : Four-row fused dot8 with whole-register loads
 */

#define GEMV_M 16
#define GEMV_K 64
#define SAMPLES 3

extern void cie_gemv_vdot16acc(
    const int8_t *W, const int8_t *x, int32_t *y,
    uint64_t *cycles, uint64_t *instret
);

extern void cie_gemv_rvv_wide_unrolled(
    const int8_t *W, const int8_t *x, int32_t *y,
    uint64_t *cycles, uint64_t *instret
);

extern void cie_gemv_schedule(
    const int8_t *W, const int8_t *x, int32_t *y,
    uint64_t *cycles, uint64_t *instret
);

extern void cie_gemv_vdot(
    const int8_t *W, const int8_t *x, int32_t *y,
    uint64_t *cycles, uint64_t *instret
);

extern void cie_gemv_rvv_tiled(
    const int8_t *W, const int8_t *x, int32_t *y,
    uint64_t *cycles, uint64_t *instret
);

extern void cie_gemv_rvv_naive(
    const int8_t *W, const int8_t *x, int32_t *y,
    uint64_t *cycles, uint64_t *instret
);

static int8_t W_mat[GEMV_M][GEMV_K] __attribute__((aligned(16)));
static int8_t x_vec[GEMV_K]         __attribute__((aligned(16)));

static int32_t y_ref[GEMV_M]        __attribute__((aligned(16)));
static int32_t y_naive[GEMV_M]      __attribute__((aligned(16)));
static int32_t y_tiled[GEMV_M]      __attribute__((aligned(16)));
static int32_t y_vdot[GEMV_M]       __attribute__((aligned(16)));
static int32_t y_vdotacc[GEMV_M]    __attribute__((aligned(16)));
static int32_t y_rvv_wide[GEMV_M]   __attribute__((aligned(16)));
static int32_t y_vdot16acc[GEMV_M]  __attribute__((aligned(16)));

static uint64_t naive_cycles[SAMPLES],     naive_instret[SAMPLES];
static uint64_t tiled_cycles[SAMPLES],     tiled_instret[SAMPLES];
static uint64_t rvv_wide_cycles[SAMPLES],  rvv_wide_instret[SAMPLES];
static uint64_t vdot_cycles[SAMPLES],      vdot_instret[SAMPLES];
static uint64_t vdotacc_cycles[SAMPLES],   vdotacc_instret[SAMPLES];
static uint64_t vdot16acc_cycles[SAMPLES], vdot16acc_instret[SAMPLES];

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
    __asm__ volatile ("csrs mstatus, %0" :: "r"(0x600UL) : "memory");

    int mis_naive = 0, mis_tiled = 0, mis_rvv_wide = 0, mis_vdot = 0, mis_vdotacc = 0, mis_vdot16acc = 0;
    uint64_t dummy_c = 0, dummy_i = 0;

    init_tensors();
    gemv_scalar_ref(W_mat, x_vec, y_ref);

    printf("===== CIE2026 Edge LLM INT8 6-Tier GEMV Benchmark =====\n");
    printf("GEMV_M=%d\n", GEMV_M);
    printf("GEMV_K=%d\n", GEMV_K);
    printf("DOT8_OPS_PER_CALL=%d\n", GEMV_M * (GEMV_K / 8));
    printf("SAMPLES=%d\n", SAMPLES);

    /* Unmeasured warm-up */
    cie_gemv_rvv_naive(&W_mat[0][0], x_vec, y_naive, &dummy_c, &dummy_i);
    cie_gemv_rvv_tiled(&W_mat[0][0], x_vec, y_tiled, &dummy_c, &dummy_i);
    cie_gemv_rvv_wide_unrolled(&W_mat[0][0], x_vec, y_rvv_wide, &dummy_c, &dummy_i);
    cie_gemv_vdot(&W_mat[0][0], x_vec, y_vdot, &dummy_c, &dummy_i);
    cie_gemv_schedule(&W_mat[0][0], x_vec, y_vdotacc, &dummy_c, &dummy_i);
    cie_gemv_vdot16acc(&W_mat[0][0], x_vec, y_vdot16acc, &dummy_c, &dummy_i);

    for (int s = 0; s < SAMPLES; s++) {
        cie_gemv_rvv_naive(&W_mat[0][0], x_vec, y_naive, &naive_cycles[s], &naive_instret[s]);
        cie_gemv_rvv_tiled(&W_mat[0][0], x_vec, y_tiled, &tiled_cycles[s], &tiled_instret[s]);
        cie_gemv_rvv_wide_unrolled(&W_mat[0][0], x_vec, y_rvv_wide, &rvv_wide_cycles[s], &rvv_wide_instret[s]);
        cie_gemv_vdot(&W_mat[0][0], x_vec, y_vdot, &vdot_cycles[s], &vdot_instret[s]);
        cie_gemv_schedule(&W_mat[0][0], x_vec, y_vdotacc, &vdotacc_cycles[s], &vdotacc_instret[s]);
        cie_gemv_vdot16acc(&W_mat[0][0], x_vec, y_vdot16acc, &vdot16acc_cycles[s], &vdot16acc_instret[s]);
    }

    for (int m = 0; m < GEMV_M; m++) {
        if (y_naive[m]     != y_ref[m]) mis_naive++;
        if (y_tiled[m]     != y_ref[m]) mis_tiled++;
        if (y_rvv_wide[m]  != y_ref[m]) mis_rvv_wide++;
        if (y_vdot[m]      != y_ref[m]) mis_vdot++;
        if (y_vdotacc[m]   != y_ref[m]) mis_vdotacc++;
        if (y_vdot16acc[m] != y_ref[m]) mis_vdot16acc++;
    }

    for (int s = 0; s < SAMPLES; s++) {
        printf("SAMPLE_%d_GEMV_NAIVE_CYCLES=%d\n", s, (int)naive_cycles[s]);
        printf("SAMPLE_%d_GEMV_NAIVE_INSTRET=%d\n", s, (int)naive_instret[s]);
        printf("SAMPLE_%d_GEMV_BASELINE_CYCLES=%d\n", s, (int)tiled_cycles[s]);
        printf("SAMPLE_%d_GEMV_BASELINE_INSTRET=%d\n", s, (int)tiled_instret[s]);
        printf("SAMPLE_%d_GEMV_RVV_WIDE_CYCLES=%d\n", s, (int)rvv_wide_cycles[s]);
        printf("SAMPLE_%d_GEMV_RVV_WIDE_INSTRET=%d\n", s, (int)rvv_wide_instret[s]);
        printf("SAMPLE_%d_GEMV_VDOT_CYCLES=%d\n", s, (int)vdot_cycles[s]);
        printf("SAMPLE_%d_GEMV_VDOT_INSTRET=%d\n", s, (int)vdot_instret[s]);
        printf("SAMPLE_%d_GEMV_VDOTACC_CYCLES=%d\n", s, (int)vdotacc_cycles[s]);
        printf("SAMPLE_%d_GEMV_VDOTACC_INSTRET=%d\n", s, (int)vdotacc_instret[s]);
        printf("SAMPLE_%d_GEMV_VDOT16ACC_CYCLES=%d\n", s, (int)vdot16acc_cycles[s]);
        printf("SAMPLE_%d_GEMV_VDOT16ACC_INSTRET=%d\n", s, (int)vdot16acc_instret[s]);
    }

    printf("GEMV_MISMATCH_NAIVE=%d\n", mis_naive);
    printf("GEMV_MISMATCH_BASE=%d\n", mis_tiled);
    printf("GEMV_MISMATCH_RVV_WIDE=%d\n", mis_rvv_wide);
    printf("GEMV_MISMATCH_VDOT=%d\n", mis_vdot);
    printf("GEMV_MISMATCH_VDOTACC=%d\n", mis_vdotacc);
    printf("GEMV_MISMATCH_VDOT16ACC=%d\n", mis_vdot16acc);

    if (mis_naive == 0 && mis_tiled == 0 && mis_rvv_wide == 0 &&
        mis_vdot == 0 && mis_vdotacc == 0 && mis_vdot16acc == 0) {
        printf("GEMV_ALL_PASS\n");
        return 0;
    }

    printf("GEMV_FAIL\n");
    return 1;
}
