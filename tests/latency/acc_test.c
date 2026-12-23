#include <klib.h>
#include <stdint.h>

typedef uint64_t chain(const int8_t *, const int8_t *, int32_t *);
extern chain cie_acc_32, cie_acc_64;
extern chain cie_acc16_32, cie_acc16_64;
static chain *const fn[2][2] = {
    {cie_acc_32, cie_acc_64}, {cie_acc16_32, cie_acc16_64}
};
static const int8_t a[16] __attribute__((aligned(64))) = {
    127,-128,0,127,-128,0,127,-128,1,1,1,1,1,1,1,1
};
static const int8_t b[16] __attribute__((aligned(64))) = {
    2,1,127,-1,-1,-128,0,0,1,1,1,1,1,1,1,1
};
static int32_t result __attribute__((aligned(16)));
static int samples[2][8][2];

int main(void) {
    __asm__ volatile ("csrs mstatus, %0" :: "r"(0x600UL) : "memory");
    for (int width = 0; width < 2; ++width) {
        const int dot = width ? 135 : 127;
        for (int i = -1; i < 8; ++i) {
            /* Alternate 32/64 order after warming each exact chain once. */
            for (int j = 0; j < 2; ++j) {
                int k = (i + 1 + j) & 1;
                result = -1;
                uint64_t elapsed = fn[width][k](a, b, &result);
                if (result != dot * (32 << k)) {
                    printf("ACC_CHAIN_FAIL %d %d %d %d\n", width, i, k, result);
                    return 1;
                }
#ifndef CIE_QEMU_FUNCTIONAL
                if (!elapsed || elapsed > 0x7fffffff) {
                    printf("ACC_CHAIN_FAIL cycles %d %d %d\n", width, i, k);
                    return 1;
                }
#endif
                if (i >= 0) samples[width][i][k] = (int)elapsed;
            }
        }
    }
    for (int i = 0; i < 8; ++i) {
        printf("ACC_CHAIN %d %d %d\n", i, samples[0][i][0], samples[0][i][1]);
        printf("ACC_CHAIN16 %d %d %d\n", i, samples[1][i][0], samples[1][i][1]);
    }
    printf("ACC_CHAIN16_PASS\n");
    printf("ACC_CHAIN_PASS\n");
    return 0;
}
