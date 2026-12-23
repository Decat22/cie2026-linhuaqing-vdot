#include <klib.h>
#include "../../sw/include/xs_vdot.h"
#include "fixed_point.h"
#include "scale.h"

static int16_t x[64] __attribute__((aligned(16)));
static int8_t w[64] __attribute__((aligned(16)));
static int8_t out[2][96] __attribute__((aligned(16)));
static uint64_t ticks(void) {
    uint64_t value;
    __asm__ volatile("rdcycle %0" : "=r"(value) :: "memory");
    return value;
}
static int8_t clip(int v) {
    return v < -128 ? -128 : (v > 127 ? 127 : v);
}

static unsigned long read_vcsr(void) {
    unsigned long v;
    __asm__ volatile("csrr %0, vcsr" : "=r"(v) :: "memory");
    return v;
}

static void write_vcsr(unsigned long v) {
    __asm__ volatile("csrw vcsr, %0" :: "r"(v) : "memory");
}

static uint64_t run(int vec, uint32_t d) {
    int8_t *dst = out[vec]+16;
    dst[-1] = dst[64] = 93;
    uint64_t start = ticks();
    if (vec) {
        int shift = scale_shift(d);
        cie_scale64(x, w, dst, scale_multiplier(d, shift), shift);
    } else {
        int64_t m = row_reciprocal(d);
        for (int i = 0; i < 64; i++) dst[i] = clip(row_quotient(x[i]*w[i], m));
    }
    return ticks()-start;
}
/* GCC may read vlenb in the prologue to allocate vector spill slots. */
static __attribute__((noinline)) int run_tests(void) {
    const uint32_t divisors[] = {37,1,2,3,37,127,128,129,255,1023,1024,1025,32767,32768};
    unsigned long saved = read_vcsr();
    uint64_t cycles[2] = {0};
    for (int t = 0; t < (int)(sizeof(divisors)/sizeof(divisors[0])); t++) {
        int d = divisors[t];
        for (int i = 0; i < 64; i++) {
            x[i] = (int16_t)(i*4321+t*765);
            w[i] = (int8_t)(i*63-t*49);
        }
        x[0] = x[1] = -32768;
        w[0] = -128; w[1] = 127;
        x[2] = -d; w[2] = 1;
        x[3] = 0;
        x[4] = -3; w[4] = 1;
        x[5] = -4; w[5] = 1;
        for (int j = 0; j < 2; j++) {
            int k = (t+j)&1;
            write_vcsr(t & 7);
            uint64_t elapsed = run(k,d);
            if (k && read_vcsr() != (unsigned)(t & 7)) return 1;
            if (t) cycles[k] += elapsed;
            if (out[k][15] != 93 || out[k][80] != 93) return 1;
            for (int i = 0; i < 64; i++)
                if (out[k][16+i] != clip(x[i]*w[i]/d)) return 1;
        }
    }
    /* Exercise both narrowing stages against the signed division oracle. */
#ifdef FULL_DIVISOR_SWEEP
    for (int d = 1; d <= 32768; ++d) {
        int shift = scale_shift(d);
        write_vcsr(d & 7);
        cie_scale64_raw(x, w, out[1]+16, scale_multiplier(d, shift), shift);
        if (out[1][15] != 93 || out[1][80] != 93) return 2;
        for (int i = 0; i < 64; ++i)
            if (out[1][16+i] != clip(x[i]*w[i]/d)) return 3;
    }
#else
    const int raw_divisors[] = {
        1, 2, 3, 4, 7, 8, 15, 16, 31, 32, 37, 63, 64, 127, 128, 129,
        255, 256, 511, 512, 1023, 1024, 1025, 2047, 2048, 4095, 4096,
        8191, 8192, 16383, 16384, 32767, 32768
    };
    for (int idx = 0; idx < (int)(sizeof(raw_divisors)/sizeof(raw_divisors[0])); ++idx) {
        int d = raw_divisors[idx];
        int shift = scale_shift(d);
        write_vcsr(d & 7);
        cie_scale64_raw(x, w, out[1]+16, scale_multiplier(d, shift), shift);
        if (out[1][15] != 93 || out[1][80] != 93) return 2;
        for (int i = 0; i < 64; ++i)
            if (out[1][16+i] != clip(x[i]*w[i]/d)) return 3;
    }
#endif
    write_vcsr(saved);
    printf("SCALE %d %d\nSCALE_PASS\n", (int)cycles[0], (int)cycles[1]);
    return 0;
}

int main(void) {
    xs_enable_vector();
    return run_tests();
}
