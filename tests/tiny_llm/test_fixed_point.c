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
    int32_t scaled = ((n * multiplier) >> shift) + (n < 0);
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
