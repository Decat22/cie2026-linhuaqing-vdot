#include "scale.h"
#include "fixed_point.h"
#include <stdio.h>
#include <stdlib.h>

static unsigned long long cases;
static void check(int32_t n, int32_t d, int64_t m) {
    int32_t actual = row_quotient(n, m);
    if (actual != n / d) {
        fprintf(stderr, "%d / %d expected %d, got %d\n", n, d, n/d, actual);
        exit(1);
    }
    int shift = scale_shift(d);
    int64_t multiplier = scale_multiplier(d, shift);
    int64_t product = n * multiplier;
    /* Match the signed high word and SEW=32 residual shift in scale.S.
     * The two smallest divisors use a full-width widening multiply. */
    int32_t high = (int32_t)(product >> 32);
    int32_t scaled = (shift < 32 ? (int32_t)(product >> shift)
                               : high >> (shift - 32)) + (n < 0);
    if (scaled != n / d) {
        fprintf(stderr, "scale %d / %d expected %d, got %d\n", n, d, n/d, scaled);
        exit(1);
    }
    cases++;
}

int main(void) {
    const int limit = 1 << 22;
    uint32_t state = 20261222;
    for (int d = 1; d <= 32768; ++d) {
        int64_t m = row_reciprocal(d);
        int shift = scale_shift(d);
        for (int bits = 30; bits <= 38; bits += (bits == 30 ? 2 : 6)) {
            if (scale_reciprocal(d, bits) != (UINT64_C(1) << bits) / d + 1) {
                fprintf(stderr, "reciprocal mismatch d=%d shift=%d\n", d, bits);
                return 1;
            }
        }
        int expected = d <= 2 ? 30 : d <= 1023 ? 32 : 38;
        if (shift != expected || (INT64_C(1) << shift) <= (int64_t)limit * d ||
            (INT64_C(1) << shift) / d + 1 != scale_multiplier(d, shift)) {
            fprintf(stderr, "invalid scale reciprocal for d=%d, shift=%d\n", d, shift);
            return 1;
        }
        int q[] = {0, 1, 2, 7, 63, 127, 128, 129, limit/d - 1, limit/d};
        for (unsigned i = 0; i < sizeof(q)/sizeof(*q); i++)
            for (int offset = -2; offset <= 2; offset++) {
                int n = d*q[i] + offset;
                if (n > limit) continue;
                check(n, d, m);
                check(-n, d, m);
            }
        check(limit, d, m);
        check(-limit, d, m);
        for (int i = 0; i < 256; i++) {
            state = state * 1664525u + 1013904223u;
            check((int)(state >> 9) - limit, d, m);
        }
    }
    printf("QUOTIENT_PASS cases=%llu\n", cases);
    return 0;
}
