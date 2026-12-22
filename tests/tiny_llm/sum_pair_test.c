#include <klib.h>
#include "../../sw/include/xs_vdot.h"
#include "post.h"

extern uint64_t cie_sum_pair64(const int16_t *);
static int16_t x[64] __attribute__((aligned(64)));
static uint32_t cycles[8][2];

static inline uint64_t ticks(void) {
    uint64_t t;
    __asm__ volatile("rdcycle %0" : "=r"(t) :: "memory");
    return t;
}

int main(void) {
    xs_enable_vector();
    uint32_t seed = 0x20261222u;
    for (int trial = -1; trial < 8; ++trial) {
        uint64_t ref = 0;
        for (int i = 0; i < 64; ++i) {
            seed = 1664525u * seed + 1013904223u;
            int16_t v = trial < 0 ? 0 : trial == 0 ? -32768 : trial == 1 ? 32767 :
                        trial == 2 ? (i == 63 ? -32768 : 0) : (int16_t)(seed >> 16);
            x[i] = v;
            ref += (uint32_t)(v * v);
        }
        if (trial == 0 && ref != (UINT64_C(1) << 36)) return 1;
        for (int j = 0; j < 2; ++j) {
            int b = (trial + 1 + j) & 1;
            uint64_t begin = ticks();
            uint64_t got = b ? cie_sum_pair64(x) : cie_sum_sq64(x);
            uint64_t end = ticks();
            if (got != ref) return 1;
            if (trial >= 0) cycles[trial][b] = end - begin;
        }
    }
    for (int t = 0; t < 8; ++t)
        printf("SUM_PAIR %d %d %d\n", t, (int)cycles[t][0], (int)cycles[t][1]);
    printf("SUM_PAIR_PASS\n");
    return 0;
}
