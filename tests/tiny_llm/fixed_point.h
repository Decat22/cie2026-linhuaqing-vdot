#ifndef TINY_FIXED_POINT_H
#define TINY_FIXED_POINT_H

#include <stdint.h>
#include "scale.h"

/* Both model divisions share d over a row. Here 1 <= d <= 2^15 and
 * |n| <= 2^22. m/2^38 strictly exceeds 1/d by at most 2^-38.
 * For nonzero n the excess in |n|/d is below 1/d, so the integer part
 * is unchanged and the approximate magnitude is never integral.
 * Arithmetic right shift rounds negative products down. Adding one for
 * negative inputs restores C truncation, including exact multiples.
 * The largest product is below 2^61. */
static inline int64_t row_reciprocal(uint32_t d) {
    return (int64_t)scale_reciprocal(d, 38);
}

static inline int32_t row_quotient(int32_t n, int64_t m) {
    return (int32_t)((n * m) >> 38) + (n < 0);
}
#endif
