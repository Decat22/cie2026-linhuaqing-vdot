#ifndef TINY_MIX_H
#define TINY_MIX_H
#include <stdint.h>
#include "scale.h"

/* One 16-channel head, stride 64 bytes, 1..8 positions. Positive
 * weights <=1024 include the maximum score's weight of 1024.
 * The weighted mean stays in INT8 range, so narrowing needs no clamp. */
void cie_mix16(const int8_t *values, const uint32_t *weights, int count,
               int8_t *dst, int32_t multiplier);
/* Four heads at once.  values is [time][head][16], weights is [time][4],
 * and multipliers contains one Q38 reciprocal per head. */
void cie_mix64(const int8_t *values, const uint32_t *weights, int count,
               int8_t *dst, const int32_t *multipliers);
static inline void mix_head(const int8_t *values, const uint32_t *weights,
                            int count, int8_t *dst, uint32_t sum) {
    cie_mix16(values, weights, count, dst, scale_multiplier(sum, 38));
}
#endif
