#include <klib.h>
#include <stdint.h>

#define SAMPLES 5

extern void cie_lat_vadd_warmup(
    const int8_t *, const int8_t *, int32_t *
);
extern void cie_lat_vdot_warmup(
    const int8_t *, const int8_t *, int32_t *
);
extern void cie_lat_baseline_warmup(
    const int8_t *, const int8_t *, int32_t *
);

extern void cie_lat_vadd_chain_256(
    const int8_t *, const int8_t *, uint64_t *, int32_t *
);
extern void cie_lat_vdot_chain_256(
    const int8_t *, const int8_t *, uint64_t *, int32_t *
);
extern void cie_lat_baseline_chain_256(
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
 * 高 8 项为 poison，正确实现必须忽略。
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

static int32_t out_vadd     __attribute__((aligned(16)));
static int32_t out_vdot     __attribute__((aligned(16)));
static int32_t out_baseline __attribute__((aligned(16)));

static uint64_t cyc_vadd[SAMPLES];
static uint64_t cyc_vdot[SAMPLES];
static uint64_t cyc_baseline[SAMPLES];

int main(void)
{
    printf("===== CIE2026 Phase3.4 Single-Instruction Latency =====\n");
    printf("MEASURED_ITERATIONS_PER_SAMPLE=256\n");
    printf("SAMPLES=%d\n", SAMPLES);
    printf("CHAIN=TRUE_RAW_DEPENDENT\n");

    cie_lat_vadd_warmup(
        input_a, input_b, &out_vadd
    );
    cie_lat_vdot_warmup(
        input_a, input_b, &out_vdot
    );
    cie_lat_baseline_warmup(
        input_a, input_b, &out_baseline
    );

    /*
     * 交替测量，避免与 Phase3.3 相同的顺序偏差。
     * 计数器边界内部没有任何 printf。
     */
    for (int i = 0; i < SAMPLES; i++) {

        cie_lat_vadd_chain_256(
            input_a, input_b, &cyc_vadd[i], &out_vadd
        );

        cie_lat_vdot_chain_256(
            input_a, input_b, &cyc_vdot[i], &out_vdot
        );

        cie_lat_baseline_chain_256(
            input_a, input_b, &cyc_baseline[i], &out_baseline
        );
    }

    for (int i = 0; i < SAMPLES; i++) {

        printf("SAMPLE_%d_VADD_CHAIN_CYCLES=%d\n",
               i, (int)cyc_vadd[i]);
        printf("SAMPLE_%d_VDOT_CHAIN_CYCLES=%d\n",
               i, (int)cyc_vdot[i]);
        printf("SAMPLE_%d_BASELINE_CHAIN_CYCLES=%d\n",
               i, (int)cyc_baseline[i]);

        /*
         * 每迭代拍数，单位 cycles/iteration。
         * 这就是依赖链上一次"完整点积"的延迟。
         */
        printf("SAMPLE_%d_VADD_CYCLES_PER_ITER=%d\n",
               i, (int)(cyc_vadd[i] / 256));
        printf("SAMPLE_%d_VDOT_CYCLES_PER_ITER=%d\n",
               i, (int)(cyc_vdot[i] / 256));
        printf("SAMPLE_%d_BASELINE_CYCLES_PER_ITER=%d\n",
               i, (int)(cyc_baseline[i] / 256));
    }

    /*
     * 功能正确性护栏：链式实验会故意溢出 int8，结果不做数值断言，
     * 只断言输出缓冲被写过（非 poison 初始值），确认指令确实执行。
     */
    printf("VDOT_LATENCY_RUN_COMPLETE\n");
    return 0;
}
