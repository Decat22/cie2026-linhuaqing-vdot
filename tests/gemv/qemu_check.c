/* RV64 Linux user mode only. Exercise the real vector loads and stores,
 * including the final prefetch, against inaccessible guard pages. */
#include <klib.h>
#include <stdint.h>

typedef void kernel(const int8_t *, const int8_t *, int32_t *, uint64_t *, uint64_t *);
extern kernel cie_gemv_rvv_naive, cie_gemv_rvv_tiled, cie_gemv_rvv_wide_unrolled;
extern kernel cie_gemv_vdot, cie_gemv_schedule, cie_gemv_vdot16acc;
static kernel *const kernels[] = {
    cie_gemv_rvv_naive, cie_gemv_rvv_tiled, cie_gemv_rvv_wide_unrolled,
    cie_gemv_vdot, cie_gemv_schedule, cie_gemv_vdot16acc,
};

enum { PAGE = 4096, M = 16, K = 64, GUARD = 0x55555555 };
static int8_t pages[5][PAGE] __attribute__((aligned(PAGE)));
static int32_t result[M+2] __attribute__((aligned(16)));

static long protect(int8_t *page) {
    register long a0 __asm__("a0") = (long)page;
    register long a1 __asm__("a1") = PAGE;
    register long a2 __asm__("a2") = 0;   /* PROT_NONE */
    register long a7 __asm__("a7") = 226; /* Linux/riscv mprotect */
    __asm__ volatile("ecall" : "+r"(a0) : "r"(a1), "r"(a2), "r"(a7) : "memory");
    return a0;
}

static uint32_t seed = 20261223;
static int8_t sample(void) {
    seed = seed * 1664525u + 1013904223u;
    return (int8_t)(seed >> 24);
}

int main(void) {
    xs_enable_vector();
    if (protect(pages[0]) || protect(pages[2]) || protect(pages[4])) return 1;
    for (int test = 0; test < 512; ++test) {
        /* Alternate guard sides, including every one-hot and extremal input. */
        int n = test / 2;
        int8_t *x = pages[1] + (test % 2 ? 0 : PAGE-K);
        int8_t *w = pages[3] + (test % 2 ? 0 : PAGE-M*K);
        int32_t ref[M];
        for (int j = 0; j < K; ++j)
            x[j] = n < K ? -(n == j) : n <= K+1 ? -128 : sample();
        for (int i = 0; i < M; ++i) {
            int32_t sum = 0;
            for (int j = 0; j < K; ++j) {
                int8_t value = n == K ? -128 : n == K+1 ? 127 : sample();
                w[i*K+j] = value;
                sum += x[j] * value;
            }
            ref[i] = sum;
        }
        for (unsigned k = 0; k < sizeof(kernels)/sizeof(*kernels); ++k) {
            uint64_t cycles, instret;
            for (int i = 0; i < M+2; ++i) result[i] = GUARD;
            kernels[k](w, x, result+1, &cycles, &instret);
            if (result[0] != GUARD || result[M+1] != GUARD) return 10+k;
            for (int i = 0; i < M; ++i)
                if (result[i+1] != ref[i]) return 20+k;
        }
    }
    return 0;
}
