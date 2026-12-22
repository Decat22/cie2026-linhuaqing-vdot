#include <stdint.h>
#include <klib.h>
#include "../../sw/include/xs_vdot.h"
#include "isqrt.h"
#include "post.h"
#include "scale.h"

extern uint64_t cie_residual_sum_sq64(const int32_t *, int16_t *);

static int32_t proj[64] __attribute__((aligned(64)));
static int16_t base[64] __attribute__((aligned(64)));
static int16_t ref_res[2][66] __attribute__((aligned(64)));
static int8_t weight[64] __attribute__((aligned(64)));
static int8_t ref_out[2][66] __attribute__((aligned(64)));
static uint64_t cyc[2];

static inline uint64_t ticks(void) {
    uint64_t x;
    __asm__ volatile("rdcycle %0" : "=r"(x) :: "memory");
    return x;
}

static void prepare(int which, int seed) {
    ref_res[which][0] = 0x1234;
    ref_res[which][65] = -0x1234;
    ref_out[which][0] = 91;
    ref_out[which][65] = -91;
    for (int i = 0; i < 64; i++) {
        ref_res[which][i+1] = base[i];
        ref_out[which][i+1] = 0;
    }
    (void)seed;
}

static void reference(int which) {
    cie_residual64(proj, ref_res[which]+1);
    uint64_t ss = cie_sum_sq64(ref_res[which]+1);
    uint32_t rms = isqrt_u32((uint32_t)(ss >> 6) + 1u);
    int shift = scale_shift(rms);
    cie_scale64(ref_res[which]+1, weight, ref_out[which]+1,
                scale_multiplier(rms, shift), shift);
}

static void fused(int which) {
    uint64_t ss = cie_residual_sum_sq64(proj, ref_res[which]+1);
    uint32_t rms = isqrt_u32((uint32_t)(ss >> 6) + 1u);
    int shift = scale_shift(rms);
    cie_scale64(ref_res[which]+1, weight, ref_out[which]+1,
                scale_multiplier(rms, shift), shift);
}

int main(void) {
    xs_enable_vector();
    for (int sample = -1; sample < 8; sample++) {
        for (int i = 0; i < 64; i++) {
            base[i] = (int16_t)(i*1973 + sample*1777);
            proj[i] = ((i*7919 + sample*23471) & 4194303) - 2097152;
            weight[i] = (int8_t)(i*71 - sample*43);
        }
        if (sample == 0) {
            for (int i = 0; i < 64; i++) {
                base[i] = i & 1 ? -32768 : 32767;
                proj[i] = i & 1 ? -2097152 : 2097151;
            }
        }
        prepare(0, sample);
        prepare(1, sample);
        uint64_t a, b;
        if (sample & 1) {
            a = ticks(); reference(0); b = ticks();
            if (sample >= 0) cyc[0] += b-a;
            a = ticks(); fused(1); b = ticks();
            if (sample >= 0) cyc[1] += b-a;
        } else {
            a = ticks(); fused(1); b = ticks();
            if (sample >= 0) cyc[1] += b-a;
            a = ticks(); reference(0); b = ticks();
            if (sample >= 0) cyc[0] += b-a;
        }
        for (int i = 0; i < 66; i++)
            if (ref_res[0][i] != ref_res[1][i] || ref_out[0][i] != ref_out[1][i]) {
                printf("RESNORM_FAIL %d %d %d %d %d %d\n", sample, i,
                       ref_res[0][i], ref_res[1][i], ref_out[0][i], ref_out[1][i]);
                return 1;
            }
    }
    printf("RESNORM %llu %llu\n", (unsigned long long)cyc[0],
           (unsigned long long)cyc[1]);
    printf("RESNORM_PASS\n");
    return 0;
}
