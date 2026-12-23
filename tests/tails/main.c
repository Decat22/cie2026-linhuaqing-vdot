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

/* Keep vector-register allocation out of the M-mode entry prologue. */
static __attribute__((noinline)) int check_intrinsics(void) {
    const uint32_t poison[4] = {0xffffffffu, 0xdeadbeefu, 0xdeadbeefu, 0xdeadbeefu};
    int32_t out[4];
    vint32m1_t acc = __riscv_vle32_v_i32m1((const int32_t *)poison, 4);
    vint8m1_t a = __riscv_vle8_v_i8m1(weights, 16);
    vint8m1_t b = __riscv_vle8_v_i8m1(x, 16);
    __asm__ volatile ("vsetivli zero, 16, e8, m1, ta, ma" :: "vr"(a), "vr"(b), "vr"(acc));
    vint32m1_t plain = xs_vdot16_vv_i32m1(a, b);
    vint32m1_t fused = xs_vdot16acc_vv_i32m1(acc, a, b);
    __riscv_vse32_v_i32m1(out, plain, 4);
    int32_t ref = reference(weights, 16);
    if (out[0] != ref || out[1] || out[2] || out[3]) return 1;
    __riscv_vse32_v_i32m1(out, fused, 4);
    return out[0] != ref - 1 || out[1] || out[2] || out[3];
}

static __attribute__((noinline)) int check_tails(void) {
    int dots = 0, gemv = 0;
    for (size_t i = 0; i < sizeof(weights); i++) weights[i] = (int8_t)(i * 17 - 128);
    for (size_t i = 0; i < sizeof(x); i++) x[i] = (int8_t)(i * 31 - 128);
    if (check_intrinsics()) {
        printf("INTRINSIC_FAIL\n");
        return 1;
    }
    for (size_t k = 0; k <= 65; k++) {
        int32_t ref = reference(weights, k);
        if (xs_dot_i8_rvv(weights, x, k) != ref ||
            xs_dot_i8_vdot(weights, x, k) != ref ||
            xs_dot_i8_vdotacc(weights, x, k) != ref ||
            xs_dot_i8_vdot16(weights, x, k) != ref ||
            xs_dot_i8_vdot16acc(weights, x, k) != ref) {
            printf("DOT_FAIL k=%d\n", (int)k);
            return 1;
        }
        dots += 5;
    }
    const uint8_t widths[] = {0, 1, 7, 8, 15, 16, 17, 24, 31, 32, 65};
    for (size_t i = 0; i < sizeof(widths); i++) {
        size_t k = widths[i];
        for (size_t m = 0; m <= 7; m++) {
            for (int wide = 0; wide <= 1; ++wide) {
                for (size_t j = 0; j < 9; j++) y[j] = 0x55555555;
                if (wide) xs_gemv_i8_vdot16acc(weights, x, y+1, m, k);
                else xs_gemv_i8_vdotacc(weights, x, y+1, m, k);
                if (y[0] != 0x55555555 || y[m+1] != 0x55555555) return 1;
                for (size_t r = 0; r < m; r++)
                    if (y[r+1] != reference(weights + r*k, k)) {
                        printf("GEMV_FAIL wide=%d m=%d k=%d row=%d\n", wide, (int)m, (int)k, (int)r);
                        return 1;
                    }
                ++gemv;
            }
        }
    }
    printf("TAIL_PASS dots=%d gemv=%d\n", dots, gemv);
    return 0;
}

int main(void) {
    xs_enable_vector();
    return check_tails();
}
