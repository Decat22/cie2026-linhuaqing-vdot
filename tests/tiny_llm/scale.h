#ifndef TINY_SCALE_H
#define TINY_SCALE_H
#include <stdint.h>

/* Reciprocal seeds for normalized d in [1,2). The table is deliberately
 * 512 bytes so it stays in one 64-byte-aligned data block. */
static const uint16_t recip_seed[256] __attribute__((aligned(64))) = {
    65408u, 65154u, 64902u, 64652u, 64403u, 64157u, 63913u, 63670u,
    63429u, 63191u, 62953u, 62718u, 62484u, 62253u, 62022u, 61794u,
    61567u, 61342u, 61119u, 60897u, 60677u, 60458u, 60241u, 60025u,
    59811u, 59599u, 59388u, 59178u, 58970u, 58764u, 58559u, 58355u,
    58153u, 57952u, 57752u, 57554u, 57358u, 57162u, 56968u, 56775u,
    56584u, 56394u, 56205u, 56017u, 55831u, 55645u, 55461u, 55279u,
    55097u, 54917u, 54738u, 54560u, 54383u, 54207u, 54032u, 53859u,
    53687u, 53515u, 53345u, 53176u, 53008u, 52841u, 52675u, 52510u,
    52347u, 52184u, 52022u, 51861u, 51701u, 51542u, 51385u, 51228u,
    51072u, 50917u, 50763u, 50610u, 50457u, 50306u, 50156u, 50006u,
    49857u, 49710u, 49563u, 49417u, 49272u, 49128u, 48984u, 48841u,
    48700u, 48559u, 48419u, 48279u, 48141u, 48003u, 47866u, 47730u,
    47594u, 47460u, 47326u, 47193u, 47060u, 46929u, 46798u, 46668u,
    46538u, 46410u, 46281u, 46154u, 46028u, 45902u, 45776u, 45652u,
    45528u, 45405u, 45282u, 45160u, 45039u, 44918u, 44798u, 44679u,
    44560u, 44442u, 44325u, 44208u, 44092u, 43976u, 43862u, 43747u,
    43633u, 43520u, 43408u, 43296u, 43184u, 43073u, 42963u, 42853u,
    42744u, 42635u, 42527u, 42420u, 42313u, 42206u, 42100u, 41995u,
    41890u, 41786u, 41682u, 41579u, 41476u, 41374u, 41272u, 41171u,
    41070u, 40970u, 40870u, 40770u, 40672u, 40573u, 40475u, 40378u,
    40281u, 40184u, 40088u, 39993u, 39898u, 39803u, 39709u, 39615u,
    39522u, 39429u, 39336u, 39244u, 39153u, 39062u, 38971u, 38881u,
    38791u, 38701u, 38612u, 38524u, 38435u, 38347u, 38260u, 38173u,
    38086u, 38000u, 37914u, 37829u, 37744u, 37659u, 37574u, 37490u,
    37407u, 37324u, 37241u, 37158u, 37076u, 36994u, 36913u, 36832u,
    36751u, 36671u, 36591u, 36511u, 36432u, 36353u, 36275u, 36196u,
    36118u, 36041u, 35964u, 35887u, 35810u, 35734u, 35658u, 35582u,
    35507u, 35432u, 35357u, 35283u, 35209u, 35135u, 35062u, 34988u,
    34916u, 34843u, 34771u, 34699u, 34627u, 34556u, 34485u, 34414u,
    34344u, 34274u, 34204u, 34134u, 34065u, 33996u, 33927u, 33859u,
    33790u, 33723u, 33655u, 33588u, 33520u, 33454u, 33387u, 33321u,
    33255u, 33189u, 33123u, 33058u, 32993u, 32928u, 32864u, 32800u,
};
_Static_assert(sizeof(recip_seed) == 512, "reciprocal seed must be 512 bytes");

static inline int scale_shift(uint32_t d) {
    return d <= 2 ? 30 : d < 1024 ? 32 : 38;
}

/* floor(2^shift / d) + 1 for 1 <= d <= 32768, shift = 30, 32 or 38.
 * First refine the Q16 seed to a lower bound in Q30 for 2^k/d.
 * Apply the second Newton step to the residual at the target precision.
 * The first product fits 49 bits and the residual product fits 53 bits.
 * A single remainder comparison resolves the last bit. */
static inline uint64_t scale_reciprocal(uint32_t d, unsigned shift) {
    const uint64_t target = UINT64_C(1) << shift;
    if (d <= 2) return (target >> (d - 1)) + 1;
    unsigned k = (d >= 256) ? 8 : 0;
    if ((d >> k) >= 16) k += 4;
    if ((d >> k) >= 4) k += 2;
    k += (d >> k) >= 2;
    const uint32_t norm = d << (15 - k);
    const uint64_t seed = recip_seed[(norm >> 7) - 256];
    const uint64_t r = (seed * ((UINT64_C(1) << (17 + k)) - d * seed)) >> (k + 2);
    const uint64_t q0 = (r << (shift - 30)) >> k;
    const uint64_t rem = target - d * q0;
    const uint64_t q = q0 + ((rem * r) >> (30 + k));
    return q + (target - d * q >= d) + 1;
}

static inline int32_t scale_multiplier(uint32_t d, int shift) {
    return (int32_t)scale_reciprocal(d, shift);
}

void cie_scale64(const int16_t *x, const int8_t *weights, int8_t *out,
                 int32_t multiplier, int shift);
void cie_scale64_raw(const int16_t *x, const int8_t *weights, int8_t *out,
                     int32_t multiplier, int shift);
#endif
