#include <klib.h>
#include "../../sw/include/xs_vdot.h"
#ifdef DOT_TREE
#include "dot_tiled.h"
#include "dot_tree.h"
#define ORIGINAL gemv_vdot_only
#define CANDIDATE64 cie_tree64
#define CANDIDATE128 cie_tree128
#define TAG "TREE"
#else
#include "rvv_tiled.h"
#include "rvv_wide.h"
#define ORIGINAL gemv_rvv_tiled
#define CANDIDATE64 cie_rvv64
#define CANDIDATE128 cie_rvv128
#define TAG "WIDE"
#endif

static int8_t w[16*128] __attribute__((aligned(16)));
static int8_t x[128] __attribute__((aligned(16)));
static int32_t y[2][18];
static uint64_t ticks(void) {
    uint64_t t;
    __asm__ volatile("rdcycle %0" : "=r"(t) :: "memory");
    return t;
}
static uint64_t run(int which, int k) {
    y[which][0] = y[which][17] = 123;
    int32_t *z = y[which]+1;
    uint64_t a = ticks();
    if (!which) ORIGINAL(w,x,z,16,k);
    else if (k == 64) CANDIDATE64(w,x,z,16);
    else CANDIDATE128(w,x,z,16);
    return ticks()-a;
}
int main(void) {
    static uint32_t samples[2][8][2];
    xs_enable_vector();
    for (int k = 64; k <= 128; k *= 2) {
        for (int j = 0; j < 16*k; j++)
            w[j] = j < k ? -128 : j < 2*k ? 127 : (int8_t)(13*j+(j>>6));
        for (int j = 0; j < k; j++) x[j] = -128;
        for (int t = 0; t <= 8; t++) {
            if (t == 1)
                for (int j = 0; j < k; j++) x[j] = (int8_t)(j*23-128);
            uint64_t time[2];
            for (int j = 0; j < 2; j++) {
                int b = (j+t)&1;
                time[b] = run(b,k);
                if (y[b][0] != 123 || y[b][17] != 123) return 1;
            }
            for (int i = 0; i < 16; i++) {
                if (y[0][i+1] != y[1][i+1]) return 1;
                if (t <= 1) {
                    int n = 0;
                    for (int j = 0; j < k; j++) n += w[i*k+j]*x[j];
                    if (y[1][i+1] != n) return 1;
                }
            }
            if (t) {
                samples[k/64-1][t-1][0] = time[0];
                samples[k/64-1][t-1][1] = time[1];
            }
        }
    }
    /* UART traffic is absent from all intervals between timed calls. */
    for (int k = 0; k < 2; ++k)
        for (int t = 0; t < 8; ++t)
            printf(TAG " %d %d %d %d\n", 64*(k+1),t+1,
                   (int)samples[k][t][0], (int)samples[k][t][1]);
    printf(TAG "_PASS\n");
    return 0;
}
