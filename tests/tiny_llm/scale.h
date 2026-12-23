#ifndef TINY_SCALE_H
#define TINY_SCALE_H
#include <stdint.h>

/* For |n| <= 2^22, choose 2^shift > |n|*d and a signed 32-bit
 * multiplier. The same strict upper approximation as row_quotient
 * then works with signed vmulh for d >= 3. At d=1024, 2^32 is
 * no longer strictly greater than 2^22*d. At d=1 or d=2 the
 * 32-bit shift would require a multiplier larger than INT32_MAX. */
static inline int scale_shift(uint32_t d) {
    return d <= 2 ? 30 : d < 1024 ? 32 : 38;
}
static inline int32_t scale_multiplier(uint32_t d, int shift) {
    return (int32_t)((INT64_C(1) << shift) / d + 1);
}
void cie_scale64(const int16_t *x, const int8_t *weights, int8_t *out,
                 int32_t multiplier, int shift);
#endif
