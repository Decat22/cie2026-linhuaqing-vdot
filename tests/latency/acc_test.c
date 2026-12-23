#include <klib.h>
#include <stdint.h>

typedef uint64_t chain(const int8_t *, const int8_t *, int32_t *);
extern chain cie_acc_32, cie_acc_64;
static chain *const fn[] = {cie_acc_32, cie_acc_64};
static const int8_t a[8] __attribute__((aligned(16))) = {127,-128,0,127,-128,0,127,-128};
static const int8_t b[8] __attribute__((aligned(16))) = {2,1,127,-1,-1,-128,0,0};
static int32_t result __attribute__((aligned(16)));
static int samples[8][2];

int main(void) {
    __asm__ volatile ("csrs mstatus, %0" :: "r"(0x600UL) : "memory");
    for (int i = -2; i < 8; ++i) {
        for (int j = 0; j < 2; ++j) {
            int k = (i + 2 + j) & 1;
            result = -1;
            uint64_t elapsed = fn[k](a, b, &result);
            if (result != 127 * (32 << k) || !elapsed || elapsed > 0x7fffffff) {
                printf("ACC_CHAIN_FAIL %d %d %d\n", i, k, result);
                return 1;
            }
            if (i >= 0) samples[i][k] = (int)elapsed;
        }
    }
    for (int i = 0; i < 8; ++i)
        printf("ACC_CHAIN %d %d %d\n", i, samples[i][0], samples[i][1]);
    printf("ACC_CHAIN_PASS\n");
    return 0;
}
