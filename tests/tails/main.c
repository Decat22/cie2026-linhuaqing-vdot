#include <klib.h>
#include "../../sw/include/xs_vdot.h"

static int8_t weights[7 * 65] __attribute__((aligned(16)));
static int8_t x[65] __attribute__((aligned(16)));
static int32_t y[9];

static int32_t reference(const int8_t *row, size_t k) {
    int32_t sum = 0;
    for (size_t i = 0; i < k; i++) sum += (int32_t)row[i] * x[i];
    return sum;
}

int main(void) {
    xs_enable_vector();
    for (size_t i = 0; i < sizeof(weights); i++) weights[i] = (int8_t)(i * 17 - 128);
    for (size_t i = 0; i < sizeof(x); i++) x[i] = (int8_t)(i * 31 - 128);
    for (size_t k = 0; k <= 65; k++) {
        int32_t ref = reference(weights, k);
        if (xs_dot_i8_rvv(weights, x, k) != ref ||
            xs_dot_i8_vdot(weights, x, k) != ref ||
            xs_dot_i8_vdotacc(weights, x, k) != ref) {
            printf("DOT_FAIL k=%d\n", (int)k);
            return 1;
        }
    }
    const uint8_t widths[] = {0, 1, 7, 8, 15, 16, 17, 24, 31, 32, 65};
    for (size_t i = 0; i < sizeof(widths); i++) {
        size_t k = widths[i];
        for (size_t m = 0; m <= 7; m++) {
            for (size_t j = 0; j < 9; j++) y[j] = 0x55555555;
            xs_gemv_i8_vdotacc(weights, x, y+1, m, k);
            if (y[0] != 0x55555555 || y[m+1] != 0x55555555) return 1;
            for (size_t r = 0; r < m; r++)
                if (y[r+1] != reference(weights + r*k, k)) {
                    printf("GEMV_FAIL m=%d k=%d row=%d\n", (int)m, (int)k, (int)r);
                    return 1;
                }
        }
    }
    printf("TAIL_PASS dots=198 gemv=88\n");
    return 0;
}
