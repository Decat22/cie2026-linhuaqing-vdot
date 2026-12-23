#include <stdint.h>
#include <klib.h>

extern void cie_gemv_schedule(const int8_t *, const int8_t *, int32_t *, uint64_t *, uint64_t *);

extern void cie_gemv_vdot16acc(const int8_t *, const int8_t *, int32_t *, uint64_t *, uint64_t *);

static int8_t w[1024] __attribute__((aligned(16)));
static int8_t x[64] __attribute__((aligned(16)));
static int32_t output[18] __attribute__((aligned(16)));

/* Probe both ends of every dot8 lane group with row-distinct signed weights. */
int main(void) {
    __asm__ volatile ("csrs mstatus, %0" :: "r"(0x600UL) : "memory");
    uint64_t cycles, instret;
    for (int test = 0; test < 19; test++) {
        int index = (test / 2) * 8 + (test % 2) * 7;
        for (int k = 0; k < 64; k++) {
            x[k] = test < 16 ? (k == index ? -1 : 0) : test == 18 ? 0 : -128;
        }
        for (int r = 0; r < 16; r++) {
            for (int k = 0; k < 64; k++)
                w[64*r+k] = test < 16 ? (int8_t)(17*r + 3*k) : test == 16 ? -128 : 127;
        }
        for (int v16 = 0; v16 <= 1; ++v16) {
            for (int r = 0; r < 18; r++) output[r] = 0x55555555;
            if (v16) cie_gemv_vdot16acc(w, x, output+1, &cycles, &instret);
            else cie_gemv_schedule(w, x, output+1, &cycles, &instret);
            if (output[0] != 0x55555555 || output[17] != 0x55555555) return 1;
            for (int r = 0; r < 16; r++) {
                int expected = test < 16 ? -w[64*r+index] :
                               test == 16 ? 1048576 : test == 17 ? -1040384 : 0;
                if (output[r+1] != expected) {
                    printf("EDGE_FAIL v16=%d case=%d row=%d\n", v16, test, r);
                    return 1;
                }
            }
        }
    }
    printf("EDGE_PASS cases=19 kernels=2\n");
    return 0;
}
