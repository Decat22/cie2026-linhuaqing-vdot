#ifndef TINY_ISQRT_H
#define TINY_ISQRT_H
#include <stdint.h>

/* Restoring bitwise square root. The fixed 16-step loop has no divide or
 * CLZ dependency and covers the complete uint32_t domain. The model uses
 * a minimum divisor of one for the zero-variance case. */
static inline uint32_t isqrt_u32(uint32_t n) {
    uint32_t rem = n;
    uint32_t root = 0;
    uint32_t bit = 1u << 30;
    while (bit > rem) bit >>= 2;
    while (bit != 0) {
        uint32_t trial = root + bit;
        if (rem >= trial) {
            rem -= trial;
            root = (root >> 1) + bit;
        } else {
            root >>= 1;
        }
        bit >>= 2;
    }
    return root ? root : 1u;
}
#endif
