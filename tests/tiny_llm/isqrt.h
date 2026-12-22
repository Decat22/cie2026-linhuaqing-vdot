#ifndef TINY_ISQRT_H
#define TINY_ISQRT_H
#include <stdint.h>

/* Integer Newton iteration from a power-of-two upper bound. With
 * b = floor(log4(n)), sqrt(n) < 2^(b+1). This needs no CLZ extension.
 * The model uses a minimum divisor of 1. */
static inline uint32_t isqrt_u32(uint32_t n) {
    if (n < 4) return 1;
    uint32_t high = n, shift = 1;
    if (high >= 65536) { high >>= 16; shift += 8; }
    if (high >= 256)   { high >>= 8;  shift += 4; }
    if (high >= 16)    { high >>= 4;  shift += 2; }
    if (high >= 4) shift++;
    uint32_t x = 1u << shift;
    uint32_t y = (x + (n >> shift)) >> 1;
    while (y < x) {
        x = y;
        y = (x + n / x) >> 1;
    }
    return x;
}
#endif
