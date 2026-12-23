#include <klib.h>
#include <stdint.h>

#include "random_cases.h"

extern void vdot_i8(
    const int8_t *a,
    const int8_t *b,
    int32_t *out
);

static int32_t out[4] __attribute__((aligned(16)));

int main(void)
{
    __asm__ volatile ("csrs mstatus, %0" :: "r"(0x600UL) : "memory");

    int fail = 0;
    int fail_upper = 0;
    int printed = 0;

    printf("===== CIE2026 Phase3.5 Randomized Functional Test =====\n");
    printf("CASE_COUNT=%d\n", RANDOM_CASE_COUNT);
    printf("CHECK_LOW32_AND_UPPER96_CLEARED=1\n");

    for (int i = 0; i < RANDOM_CASE_COUNT; i++) {

        out[0] = 0x5A5A5A5A;
        out[1] = 0x5A5A5A5A;
        out[2] = 0x5A5A5A5A;
        out[3] = 0x5A5A5A5A;

        vdot_i8(random_a[i], random_b[i], out);

        /*
         * 检查 1：vd[31:0] 必须等于参考模型结果
         */
        if (out[0] != random_expected[i]) {
            fail++;
            if (printed < 20) {
                printf(
                    "MISMATCH idx=%d got=%d exp=%d "
                    "a0=%d b0=%d a7=%d b7=%d\n",
                    i, out[0], random_expected[i],
                    random_a[i][0], random_b[i][0],
                    random_a[i][7], random_b[i][7]
                );
                printed++;
            }
        }

        /*
         * 检查 2：vd[127:32] 必须全部清零
         *
         * 这一条是 Phase2 单用例"高半区忽略"测试的随机化扩展：
         * 256 组不同 poison，任何"误用高 8 字节"或"未清零高 96 位"
         * 的实现都会被抓住。
         */
        if (out[1] != 0 || out[2] != 0 || out[3] != 0) {
            fail_upper++;
            if (printed < 20) {
                printf(
                    "UPPER_NOT_CLEARED idx=%d out1=%d out2=%d out3=%d\n",
                    i, out[1], out[2], out[3]
                );
                printed++;
            }
        }
    }

    printf("RESULT_MISMATCH_COUNT=%d\n", fail);
    printf("UPPER_NOT_CLEARED_COUNT=%d\n", fail_upper);

    if (fail == 0 && fail_upper == 0) {
        printf("RANDOM_ALL_PASS_%d_OF_%d\n",
               RANDOM_CASE_COUNT, RANDOM_CASE_COUNT);
        return 0;
    }

    printf("RANDOM_FAIL\n");
    return 1;
}
