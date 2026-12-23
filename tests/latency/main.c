#include <klib.h>
#include <stdint.h>

#define SAMPLES 3

extern void cie_lat_vadd_chain_256(
    const int8_t *, const int8_t *, uint64_t *, int32_t *
);
extern void cie_lat_vdot_chain_256(
    const int8_t *, const int8_t *, uint64_t *, int32_t *
);
extern void cie_lat_baseline_chain_256(
    const int8_t *, const int8_t *, uint64_t *, int32_t *
);
extern void cie_lat_vdot16_chain_256(
    const int8_t *, const int8_t *, uint64_t *, int32_t *
);
extern void cie_lat_vdotacc_chain_256(
    const int8_t *, const int8_t *, uint64_t *, int32_t *
);
extern void cie_lat_vdot16acc_chain_256(
    const int8_t *, const int8_t *, uint64_t *, int32_t *
);

/*
 * 输入与 Phase3.3 性能实验保持一致（官方 8 项混合符号用例）。
 *
 * 低 8 项 =
 *   127*2 + (-128)*1 + 0*127 + 127*(-1)
 * + (-128)*(-1) + 0*(-128) + 127*0 + (-128)*0
 * = 127
 *
 * 高 8 项参与 vdot16 和 vdot16acc，8 项指令应忽略。
 */
static const int8_t input_a[16]
__attribute__((aligned(16))) = {
     127, -128,    0,  127,
    -128,    0,  127, -128,
      55,   66,   77,   88,
      99,  100,  101,  102
};

static const int8_t input_b[16]
__attribute__((aligned(16))) = {
       2,    1,  127,   -1,
      -1, -128,    0,    0,
     -55,  -66,  -77,  -88,
     -99, -100, -101, -102
};

static int32_t out_vadd      __attribute__((aligned(16)));
static int32_t out_vdot      __attribute__((aligned(16)));
static int32_t out_vdot16    __attribute__((aligned(16)));
static int32_t out_baseline  __attribute__((aligned(16)));
static int32_t out_vdotacc   __attribute__((aligned(16)));
static int32_t out_vdot16acc __attribute__((aligned(16)));

static uint64_t cyc_vadd[SAMPLES];
static uint64_t cyc_vdot[SAMPLES];
static uint64_t cyc_baseline[SAMPLES];
static uint64_t cyc_vdot16[SAMPLES];
static uint64_t cyc_vdotacc[SAMPLES];
static uint64_t cyc_vdot16acc[SAMPLES];

/* vadd.vv updates four independent low bytes, without carrying between
 * them. The upper bytes of the dot result are zero on every iteration. */
static int32_t dot_chain_reference(int terms)
{
    int8_t a[16];
    for (int j = 0; j < terms; ++j) a[j] = input_a[j];
    int32_t dot = 0;
    for (int n = 0; n < 32; ++n) {
        dot = 0;
        for (int j = 0; j < terms; ++j) dot += a[j] * input_b[j];
        for (int j = 0; j < 4; ++j)
            a[j] = (int8_t)(a[j] + (uint8_t)((uint32_t)dot >> (8*j)));
    }
    return dot;
}

int main(void)
{
    __asm__ volatile ("csrs mstatus, %0" :: "r"(0x600UL) : "memory");
    printf("===== CIE2026 Phase3.4 Single-Instruction Latency =====\n");
    printf("MEASURED_ITERATIONS_PER_SAMPLE=32\n");
    printf("SAMPLES=%d\n", SAMPLES);
    printf("CHAIN=TRUE_RAW_DEPENDENT\n");

    const int32_t expected8 = dot_chain_reference(8);
    const int32_t expected16 = dot_chain_reference(16);
    /* The discarded pass executes the same instructions and addresses as
     * every sample. Its counters are overwritten by sample zero. */
    for (int sample = -1; sample < SAMPLES; ++sample) {
        int i = sample < 0 ? 0 : sample;

        cie_lat_vadd_chain_256(
            input_a, input_b, &cyc_vadd[i], &out_vadd
        );

        cie_lat_vdot_chain_256(
            input_a, input_b, &cyc_vdot[i], &out_vdot
        );

        cie_lat_baseline_chain_256(
            input_a, input_b, &cyc_baseline[i], &out_baseline
        );

        cie_lat_vdot16_chain_256(
            input_a, input_b, &cyc_vdot16[i], &out_vdot16
        );

        cie_lat_vdotacc_chain_256(
            input_a, input_b, &cyc_vdotacc[i], &out_vdotacc
        );

        cie_lat_vdot16acc_chain_256(
            input_a, input_b, &cyc_vdot16acc[i], &out_vdot16acc
        );

        /* The first dot seeds the accumulator before the 32 timed adds. */
        int32_t dot16 = 127;
        for (int j = 8; j < 16; ++j) dot16 += input_a[j] * input_b[j];
        if (out_vdot != expected8 || out_vdot16 != expected16) {
            printf("VDOT_LATENCY_FAIL sample=%d dot8=%d dot16=%d\n",
                   sample, out_vdot, out_vdot16);
            return 1;
        }
        if (out_vdotacc != 33 * 127 || out_vdot16acc != 33 * dot16) {
            printf("VDOT_LATENCY_FAIL sample=%d acc8=%d acc16=%d\n",
                   sample, out_vdotacc, out_vdot16acc);
            return 1;
        }
    }

    for (int i = 0; i < SAMPLES; i++) {

        printf("SAMPLE_%d_VADD_CHAIN_CYCLES=%d\n",
               i, (int)cyc_vadd[i]);
        printf("SAMPLE_%d_VDOT_CHAIN_CYCLES=%d\n",
               i, (int)cyc_vdot[i]);
        printf("SAMPLE_%d_BASELINE_CHAIN_CYCLES=%d\n",
               i, (int)cyc_baseline[i]);
        printf("SAMPLE_%d_VDOT16_CHAIN_CYCLES=%d\n",
               i, (int)cyc_vdot16[i]);
        printf("SAMPLE_%d_VDOTACC_CHAIN_CYCLES=%d\n",
               i, (int)cyc_vdotacc[i]);
        printf("SAMPLE_%d_VDOT16ACC_CHAIN_CYCLES=%d\n",
               i, (int)cyc_vdot16acc[i]);

        /*
         * 每迭代拍数，单位 cycles/iteration。
         * 这就是依赖链上一次"完整点积"的延迟。
         */
        printf("SAMPLE_%d_VADD_CYCLES_PER_ITER=%d\n",
               i, (int)(cyc_vadd[i] / 32));
        printf("SAMPLE_%d_VDOT_CYCLES_PER_ITER=%d\n",
               i, (int)(cyc_vdot[i] / 32));
        printf("SAMPLE_%d_BASELINE_CYCLES_PER_ITER=%d\n",
               i, (int)(cyc_baseline[i] / 32));
    }

    printf("VDOT_LATENCY_RUN_COMPLETE\n");
    return 0;
}
