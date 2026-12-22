#include "isqrt.h"
#include <stdlib.h>
#include <stdio.h>

static void check(uint32_t n) {
    uint64_t q = isqrt_u32(n);
    if (n ? (q*q > n || (q+1)*(q+1) <= n) : q != 1) {
        fprintf(stderr, "isqrt(%u) = %u\n", n, (unsigned)q);
        exit(1);
    }
}
int main(void) {
    check(0);
    check(UINT32_MAX);
    for (uint32_t i = 1; i <= 65535; i++) {
        check(i*i-1);
        check(i*i);
        check(i*i+1);
    }
    uint32_t s = 2137;
    for (int i = 0; i < 1000000; ++i) {
        s = s*1664525u+1013904223u;
        check(s);
    }
    puts("ISQRT_PASS");
}
