#include <stdint.h>
#include <stddef.h>
#include <klib.h>
#include "../../sw/include/xs_vdot.h"

extern void cie_project64(const int8_t *, const int8_t *, int32_t *, size_t);
extern void cie_project_kv64(const int8_t *, const int8_t *, const int8_t *,
                             int32_t *, int32_t *, size_t);

static int8_t wk[64*64] __attribute__((aligned(64)));
static int8_t wv[64*64] __attribute__((aligned(64)));
static int8_t x[64] __attribute__((aligned(64)));
static int32_t old_y[2][64] __attribute__((aligned(64)));
static int32_t new_y[2][64] __attribute__((aligned(64)));

static uint64_t ticks(void) {
    uint64_t t;
    __asm__ volatile("rdcycle %0" : "=r"(t) :: "memory");
    return t;
}

int main(void) {
    xs_enable_vector();
    for (int i = 0; i < 64; ++i) x[i] = (int8_t)(i*73+5);
    for (int i = 0; i < 64*64; ++i) {
        wk[i] = (int8_t)(i*37+11);
        wv[i] = (int8_t)(i*61-29);
    }
    uint64_t old_cycles = 0, new_cycles = 0;
    int failed = 0;
    for (int run = -1; run < 8; ++run) {
        uint64_t old_delta, new_delta;
        if (run & 1) {
            uint64_t begin = ticks();
            cie_project_kv64(wk,wv,x,new_y[0],new_y[1],64);
            uint64_t middle = ticks();
            cie_project64(wk,x,old_y[0],64);
            cie_project64(wv,x,old_y[1],64);
            uint64_t end = ticks();
            new_delta = middle-begin;
            old_delta = end-middle;
        } else {
            uint64_t begin = ticks();
            cie_project64(wk,x,old_y[0],64);
            cie_project64(wv,x,old_y[1],64);
            uint64_t middle = ticks();
            cie_project_kv64(wk,wv,x,new_y[0],new_y[1],64);
            uint64_t end = ticks();
            old_delta = middle-begin;
            new_delta = end-middle;
        }
        if (run >= 0) {
            old_cycles += old_delta;
            new_cycles += new_delta;
        }
        for (int i = 0; i < 64; ++i)
            if (old_y[0][i] != new_y[0][i] || old_y[1][i] != new_y[1][i]) {
                printf("KV64_FAIL %d %d %d %d %d\n", run, i,
                       old_y[0][i], new_y[0][i], old_y[1][i] - new_y[1][i]);
                failed = 1;
                break;
            }
    }
    if (failed) return 0;
    printf("KV64 %llu %llu\n", (unsigned long long)old_cycles,
           (unsigned long long)new_cycles);
    printf("KV64_PASS\n");
    return 0;
}
