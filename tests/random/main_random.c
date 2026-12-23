#include <klib.h>
#include <stdint.h>

#include "random_cases.h"

extern void cie_random_dots(const int8_t *a, const int8_t *b, const uint32_t *old_vd,
                            uint32_t out[4][4]);

static uint32_t out[4][4] __attribute__((aligned(64)));
static uint32_t old_vd[4] __attribute__((aligned(16))) = {
    0, 0xdeadbeefu, 0xdeadbeefu, 0xdeadbeefu
};

int main(void) {
    __asm__ volatile ("csrs mstatus, %0" :: "r"(0x600UL) : "memory");
    int fail = 0, fail_upper = 0, printed = 0;
    const char *names[] = {"vdot", "vdotacc", "vdot16", "vdot16acc"};

    printf("===== CIE2026 Randomized Dot Products =====\n");
    printf("CASE_COUNT=%d\n", RANDOM_CASE_COUNT);
    printf("CHECK_LOW32_AND_UPPER96_CLEARED=1\n");
    for (int i = 0; i < RANDOM_CASE_COUNT; ++i) {
        old_vd[0] = random_acc[i];
        for (int op = 0; op < 4; ++op)
            for (int j = 0; j < 4; ++j) out[op][j] = 0x5a5a5a5a;
        cie_random_dots(random_a[i], random_b[i], old_vd, out);
        for (int op = 0; op < 4; ++op) {
            const uint32_t *vd = out[op];
            int low_bad = vd[0] != random_expected[i][op];
            int high_bad = (vd[1] | vd[2] | vd[3]) != 0;
            fail += low_bad;
            fail_upper += high_bad;
            if ((low_bad || high_bad) && printed++ < 20)
                printf("MISMATCH idx=%d op=%s acc=%x got=%x exp=%x upper=%x/%x/%x\n",
                       i, names[op], old_vd[0], vd[0], random_expected[i][op],
                       vd[1], vd[2], vd[3]);
        }
    }
    printf("RESULT_MISMATCH_COUNT=%d\n", fail);
    printf("UPPER_NOT_CLEARED_COUNT=%d\n", fail_upper);
    if (fail || fail_upper) {
        printf("RANDOM_FAIL\n");
        return 1;
    }
    printf("RANDOM_ALL_PASS_%d_OF_%d\n", RANDOM_CASE_COUNT, RANDOM_CASE_COUNT);
    return 0;
}
