#ifndef TINY_SCALE_H
#define TINY_SCALE_H
#include <stdint.h>

/* For |n| <= 2^22, choose 2^shift > |n|*d and a signed 32-bit
 * multiplier. The same strict upper approximation as row_quotient
 * then works with RVV widening multiplication, even at d=1. */
static inline int scale_shift(uint32_t d) {
    return d <= 128 ? 30 : 38;
}
static inline int32_t scale_multiplier(uint32_t d, int shift) {
    return (int32_t)((INT64_C(1) << shift) / d + 1);
}
void cie_scale64(const int16_t *x, const int8_t *weights, int8_t *out,
                 int32_t multiplier, int shift);
#endif
