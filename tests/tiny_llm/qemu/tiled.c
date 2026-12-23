/* Compare both tiled paths to scalar products at every short-row boundary. */
#include <klib.h>
#include "guard.h"
#include "../rvv_tiled.h"
#include "../dot_tiled.h"

static struct {
    int8_t before[PAGE], w[PAGE], middle[PAGE], x[PAGE], guard[PAGE];
    int32_t y[PAGE/4];
    int8_t after[PAGE];
} arena __attribute__((aligned(PAGE)));

int main(void) {
    xs_enable_vector();
    if (protect(arena.before) || protect(arena.middle) ||
        protect(arena.guard) || protect(arena.after)) return 1;
    for (int i = 0; i < PAGE; ++i) {
        arena.w[i] = (int8_t)(13*i - 9);
        arena.x[i] = (int8_t)(53*i + 17);
    }
    for (int end = 0; end < 2; ++end)
        for (int m = 0; m <= 7; ++m)
            for (int k = 0; k <= 65; ++k) {
                int8_t *w = arena.w + (end ? PAGE - m*k : 0);
                int8_t *x = arena.x + (end ? PAGE - k : 0);
                int32_t *y = arena.y + (end ? PAGE/4 - m : 0);
                for (int impl = 0; impl < 2; ++impl) {
                    for (int i = 0; i < m; ++i) y[i] = INT32_MIN;
                    if (impl) gemv_vdot_only(w, x, y, m, k);
                    else gemv_rvv_tiled(w, x, y, m, k);
                    for (int i = 0; i < m; ++i) {
                        int sum = 0;
                        for (int j = 0; j < k; ++j) sum += w[i*k+j] * x[j];
                        if (y[i] != sum) return 2 + impl;
                    }
                }
            }
    return 0;
}
