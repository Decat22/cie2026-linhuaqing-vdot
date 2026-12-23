#ifndef XS_VDOT_H
#define XS_VDOT_H

/*
 * CIE2026 XiangShan Kunminghu V2 Custom Vector INT8 Dot-Product Intrinsics
 *
 * Supported Custom-0 (opcode = 0x0b, funct3 = 0x0, vm = 1 unmasked) ISA:
 *   1. vdot.vv      vd, vs1, vs2  (funct7 = 0x01)
 *      vd[31:0]   = sum_{i=0..7} sext8(vs1.byte[i]) * sext8(vs2.byte[i])
 *      vd[127:32] = 0
 *
 *   2. vdotacc.vv   vd, vs1, vs2  (funct7 = 0x03)
 *      vd[31:0]   = (old_vd[31:0] + sum_{i=0..7} sext8(vs1.byte[i]) * sext8(vs2.byte[i])) mod 2^32
 *      vd[127:32] = 0
 *
 *   3. vdot16.vv    vd, vs1, vs2  (funct7 = 0x05)
 *      vd[31:0]   = sum_{i=0..15} sext8(vs1.byte[i]) * sext8(vs2.byte[i])
 *      vd[127:32] = 0
 *
 *   4. vdot16acc.vv vd, vs1, vs2  (funct7 = 0x07)
 *      vd[31:0]   = (old_vd[31:0] + sum_{i=0..15} sext8(vs1.byte[i]) * sext8(vs2.byte[i])) mod 2^32
 *      vd[127:32] = 0
 *
 * Dynamic Legality Contract (enforced identically in XiangShan RTL & NEMU):
 *   - mstatus.VS != Off, vtype.vill == 0, vstart == 0, vm == 1
 *   - 8-term  (vdot/vdotacc)    : SEW == e8, LMUL in {m1, mf2}, vl >= 8
 *   - 16-term (vdot16/vdot16acc): SEW == e8, LMUL == m1,        vl >= 16
 *
 * Zero Toolchain Patch Requirement:
 *   Maps v0..v31 to their 5-bit architectural register indices via assembler
 *   symbol resolution / GPR index aliases for `.insn r`, enabling both explicit
 *   hand-scheduled kernels and compiler-register-allocated `"=vr"` RVV C intrinsics
 *   on stock upstream riscv64-linux-gnu-gcc (Binutils 2.38+) and Clang without
 *   modifying the compiler or assembler.
 */

#include <stdint.h>
#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

static inline void xs_enable_vector(void) {
    uintptr_t vs_bits = 0x600UL;
    __asm__ volatile ("csrs mstatus, %0" :: "r"(vs_bits) : "memory");
}

/* Map vector register tokens v0..v31 to x0..x31 5-bit encoding aliases for `.insn r` */
#define _XS_XREG_v0  x0
#define _XS_XREG_v1  x1
#define _XS_XREG_v2  x2
#define _XS_XREG_v3  x3
#define _XS_XREG_v4  x4
#define _XS_XREG_v5  x5
#define _XS_XREG_v6  x6
#define _XS_XREG_v7  x7
#define _XS_XREG_v8  x8
#define _XS_XREG_v9  x9
#define _XS_XREG_v10 x10
#define _XS_XREG_v11 x11
#define _XS_XREG_v12 x12
#define _XS_XREG_v13 x13
#define _XS_XREG_v14 x14
#define _XS_XREG_v15 x15
#define _XS_XREG_v16 x16
#define _XS_XREG_v17 x17
#define _XS_XREG_v18 x18
#define _XS_XREG_v19 x19
#define _XS_XREG_v20 x20
#define _XS_XREG_v21 x21
#define _XS_XREG_v22 x22
#define _XS_XREG_v23 x23
#define _XS_XREG_v24 x24
#define _XS_XREG_v25 x25
#define _XS_XREG_v26 x26
#define _XS_XREG_v27 x27
#define _XS_XREG_v28 x28
#define _XS_XREG_v29 x29
#define _XS_XREG_v30 x30
#define _XS_XREG_v31 x31

#define _XS_STR1(x) #x
#define _XS_STR(x)  _XS_STR1(x)

/*
 * `.insn r opcode, funct3, funct7, rd, rs1, rs2`
 *   rd  -> bits [11:7]  (vd)
 *   rs1 -> bits [19:15] (vs1)
 *   rs2 -> bits [24:20] (vs2)
 */
#define XS_ASM_VDOT_VV(vd, vs1, vs2) \
    ".insn r 0x0b, 0x0, 0x01, " _XS_STR(_XS_XREG_##vd) ", " _XS_STR(_XS_XREG_##vs1) ", " _XS_STR(_XS_XREG_##vs2) "\n\t"

#define XS_ASM_VDOTACC_VV(vd, vs1, vs2) \
    ".insn r 0x0b, 0x0, 0x03, " _XS_STR(_XS_XREG_##vd) ", " _XS_STR(_XS_XREG_##vs1) ", " _XS_STR(_XS_XREG_##vs2) "\n\t"

#define XS_ASM_VDOT16_VV(vd, vs1, vs2) \
    ".insn r 0x0b, 0x0, 0x05, " _XS_STR(_XS_XREG_##vd) ", " _XS_STR(_XS_XREG_##vs1) ", " _XS_STR(_XS_XREG_##vs2) "\n\t"

#define XS_ASM_VDOT16ACC_VV(vd, vs1, vs2) \
    ".insn r 0x0b, 0x0, 0x07, " _XS_STR(_XS_XREG_##vd) ", " _XS_STR(_XS_XREG_##vs1) ", " _XS_STR(_XS_XREG_##vs2) "\n\t"

/* Symbol table mapping compiler-allocated %0..%2 ("v0".."v31") to 0..31 at assembly time */
#define _XS_EMIT_VREG_SYMS \
    ".ifndef __xs_vreg_syms_defined\n\t" \
    ".set __xs_vreg_syms_defined, 1\n\t" \
    ".irp n,0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31\n\t" \
    ".set __xs_reg_v\\n, \\n\n\t" \
    ".endr\n\t" \
    ".endif\n\t"

#if defined(__riscv_v_intrinsic) || defined(__riscv_vector)
#include <riscv_vector.h>

/*
 * Register-Allocated RVV C Intrinsics (works on stock GCC/Clang without compiler patches):
 *   Caller ensures active vtype is SEW=e8, LMUL in {m1, mf2}, vl >= 8.
 */
static inline vint32m1_t xs_vdot_vv_i32m1(vint8m1_t vs1, vint8m1_t vs2) {
    vint32m1_t vd;
    __asm__ volatile (
        _XS_EMIT_VREG_SYMS
        ".word (0x0200000b | (__xs_reg_%0 << 7) | (__xs_reg_%1 << 15) | (__xs_reg_%2 << 20))"
        : "=vr"(vd)
        : "vr"(vs1), "vr"(vs2)
    );
    return vd;
}

static inline vint32m1_t xs_vdotacc_vv_i32m1(vint32m1_t acc, vint8m1_t vs1, vint8m1_t vs2) {
    __asm__ volatile (
        _XS_EMIT_VREG_SYMS
        ".word (0x0600000b | (__xs_reg_%0 << 7) | (__xs_reg_%1 << 15) | (__xs_reg_%2 << 20))"
        : "+vr"(acc)
        : "vr"(vs1), "vr"(vs2)
    );
    return acc;
}
/* 16 terms require SEW=e8, LMUL=m1 and vl=16 at the instruction. */
static inline vint32m1_t xs_vdot16_vv_i32m1(vint8m1_t vs1, vint8m1_t vs2) {
    vint32m1_t vd;
    __asm__ volatile (
        _XS_EMIT_VREG_SYMS
        ".word (0x0a00000b | (__xs_reg_%0 << 7) | (__xs_reg_%1 << 15) | (__xs_reg_%2 << 20))"
        : "=vr"(vd)
        : "vr"(vs1), "vr"(vs2)
    );
    return vd;
}

static inline vint32m1_t xs_vdot16acc_vv_i32m1(vint32m1_t acc, vint8m1_t vs1, vint8m1_t vs2) {
    __asm__ volatile (
        _XS_EMIT_VREG_SYMS
        ".word (0x0e00000b | (__xs_reg_%0 << 7) | (__xs_reg_%1 << 15) | (__xs_reg_%2 << 20))"
        : "+vr"(acc)
        : "vr"(vs1), "vr"(vs2)
    );
    return acc;
}
#endif /* __riscv_vector */

/*
 * High-level C-callable INT8 dot-product kernels (supports arbitrary K >= 0)
 */
static inline int32_t xs_dot_i8_rvv(const int8_t *a, const int8_t *b, size_t K) {
    uint32_t out = 0;
    size_t chunks8 = K >> 3;
    if (chunks8 > 0) {
        __asm__ volatile (
            "vsetivli zero, 1, e32, m1, ta, ma\n\t"
            "vmv.v.i  v24, 0\n\t"
            "1:\n\t"
            "vsetivli zero, 8, e8, mf2, ta, ma\n\t"
            "vle8.v   v8, (%[pa])\n\t"
            "vle8.v   v9, (%[pb])\n\t"
            "addi     %[pa], %[pa], 8\n\t"
            "addi     %[pb], %[pb], 8\n\t"
            "vwmul.vv v10, v8, v9\n\t"
            "vsetivli zero, 8, e16, m1, ta, ma\n\t"
            "vwredsum.vs v24, v10, v24\n\t"
            "addi     %[n], %[n], -1\n\t"
            "bnez     %[n], 1b\n\t"
            "vsetivli zero, 1, e32, m1, ta, ma\n\t"
            "vmv.x.s  %[res], v24\n\t"
            : [pa] "+&r"(a), [pb] "+&r"(b), [n] "+&r"(chunks8), [res] "=r"(out)
            :
            : "v8", "v9", "v10", "v11", "v24", "memory"
        );
    }
    size_t rem = K & 7u;
    for (size_t i = 0; i < rem; i++) {
        out += (int32_t)a[i] * (int32_t)b[i];
    }
    return out;
}

static inline int32_t xs_dot_i8_vdot(const int8_t *a, const int8_t *b, size_t K) {
    uint32_t out = 0;
    size_t chunks16 = K >> 4;
    if (chunks16 > 0) {
        __asm__ volatile (
            "vsetivli zero, 1, e32, m1, ta, ma\n\t"
            "vmv.v.i  v24, 0\n\t"
            "1:\n\t"
            "vsetivli zero, 16, e8, m1, ta, ma\n\t"
            "vle8.v   v8,  (%[pa])\n\t"
            "vle8.v   v10, (%[pb])\n\t"
            "addi     %[pa], %[pa], 16\n\t"
            "addi     %[pb], %[pb], 16\n\t"
            "vslidedown.vi v9,  v8,  8\n\t"
            "vslidedown.vi v11, v10, 8\n\t"
            XS_ASM_VDOT_VV(v12, v8,  v10)
            XS_ASM_VDOT_VV(v13, v9,  v11)
            "vsetivli zero, 1, e32, m1, ta, ma\n\t"
            "vadd.vv  v12, v12, v13\n\t"
            "vadd.vv  v24, v24, v12\n\t"
            "addi     %[n], %[n], -1\n\t"
            "bnez     %[n], 1b\n\t"
            "vmv.x.s  %[res], v24\n\t"
            : [pa] "+&r"(a), [pb] "+&r"(b), [n] "+&r"(chunks16), [res] "=r"(out)
            :
            : "v8", "v9", "v10", "v11", "v12", "v13", "v24", "memory"
        );
    }
    if (K & 8u) {
        int32_t tail8 = 0;
        __asm__ volatile (
            "vsetivli zero, 8, e8, mf2, ta, ma\n\t"
            "vle8.v   v8, (%[pa])\n\t"
            "vle8.v   v9, (%[pb])\n\t"
            "addi     %[pa], %[pa], 8\n\t"
            "addi     %[pb], %[pb], 8\n\t"
            XS_ASM_VDOT_VV(v12, v8, v9)
            "vsetivli zero, 1, e32, m1, ta, ma\n\t"
            "vmv.x.s  %[res], v12\n\t"
            : [pa] "+&r"(a), [pb] "+&r"(b), [res] "=r"(tail8)
            :
            : "v8", "v9", "v12", "memory"
        );
        out += tail8;
    }
    size_t rem = K & 7u;
    for (size_t i = 0; i < rem; i++) {
        out += (int32_t)a[i] * (int32_t)b[i];
    }
    return out;
}

static inline int32_t xs_dot_i8_vdotacc(const int8_t *a, const int8_t *b, size_t K) {
    uint32_t out = 0;
    size_t chunks16 = K >> 4;
    if (chunks16 > 0) {
        __asm__ volatile (
            "vsetivli zero, 16, e8, m1, ta, ma\n\t"
            "vle8.v   v8,  (%[pa])\n\t"
            "vle8.v   v10, (%[pb])\n\t"
            "addi     %[pa], %[pa], 16\n\t"
            "addi     %[pb], %[pb], 16\n\t"
            "vslidedown.vi v9,  v8,  8\n\t"
            "vslidedown.vi v11, v10, 8\n\t"
            XS_ASM_VDOT_VV(v24, v8, v10)
            XS_ASM_VDOT_VV(v25, v9, v11)
            "addi     %[n], %[n], -1\n\t"
            "beqz     %[n], 2f\n\t"
            "1:\n\t"
            "vle8.v   v8,  (%[pa])\n\t"
            "vle8.v   v10, (%[pb])\n\t"
            "addi     %[pa], %[pa], 16\n\t"
            "addi     %[pb], %[pb], 16\n\t"
            "vslidedown.vi v9,  v8,  8\n\t"
            "vslidedown.vi v11, v10, 8\n\t"
            XS_ASM_VDOTACC_VV(v24, v8, v10)
            XS_ASM_VDOTACC_VV(v25, v9, v11)
            "addi     %[n], %[n], -1\n\t"
            "bnez     %[n], 1b\n\t"
            "2:\n\t"
            "vsetivli zero, 1, e32, m1, ta, ma\n\t"
            "vadd.vv  v24, v24, v25\n\t"
            "vmv.x.s  %[res], v24\n\t"
            : [pa] "+&r"(a), [pb] "+&r"(b), [n] "+&r"(chunks16), [res] "=r"(out)
            :
            : "v8", "v9", "v10", "v11", "v24", "v25", "memory"
        );
    }
    if (K & 8u) {
        int32_t tail8 = 0;
        __asm__ volatile (
            "vsetivli zero, 8, e8, mf2, ta, ma\n\t"
            "vle8.v   v8, (%[pa])\n\t"
            "vle8.v   v9, (%[pb])\n\t"
            "addi     %[pa], %[pa], 8\n\t"
            "addi     %[pb], %[pb], 8\n\t"
            XS_ASM_VDOT_VV(v24, v8, v9)
            "vsetivli zero, 1, e32, m1, ta, ma\n\t"
            "vmv.x.s  %[res], v24\n\t"
            : [pa] "+&r"(a), [pb] "+&r"(b), [res] "=r"(tail8)
            :
            : "v8", "v9", "v24", "memory"
        );
        out += tail8;
    }
    size_t rem = K & 7u;
    for (size_t i = 0; i < rem; i++) {
        out += (int32_t)a[i] * (int32_t)b[i];
    }
    return out;
}

/* The 16-term paths never read beyond the last complete vector. Accumulate
 * scalar tails as unsigned words to match the ISA's wraparound semantics. */
static inline int32_t xs_dot_i8_vdot16(const int8_t *a, const int8_t *b, size_t K) {
    uint32_t out = 0;
    size_t n = K / 16;
    if (n) {
        __asm__ volatile (
            "vsetivli zero, 1, e32, m1, ta, ma\n\t"
            "vmv.v.i v24, 0\n\t"
            "1:\n\t"
            "vsetivli zero, 16, e8, m1, ta, ma\n\t"
            "vle8.v v8, (%[a])\n\t"
            "vle8.v v9, (%[b])\n\t"
            "addi %[a], %[a], 16\n\t"
            "addi %[b], %[b], 16\n\t"
            XS_ASM_VDOT16_VV(v10, v8, v9)
            "addi %[n], %[n], -1\n\t"
            "vsetivli zero, 1, e32, m1, ta, ma\n\t"
            "vadd.vv v24, v24, v10\n\t"
            "bnez %[n], 1b\n\t"
            "vmv.x.s %[sum], v24\n\t"
            : [a] "+&r"(a), [b] "+&r"(b), [n] "+&r"(n), [sum] "=r"(out)
            :: "v8", "v9", "v10", "v24", "memory");
    }
    for (size_t i = 0; i < K % 16; ++i) out += (int32_t)a[i] * b[i];
    return (int32_t)out;
}

static inline int32_t xs_dot_i8_vdot16acc(const int8_t *a, const int8_t *b, size_t K) {
    uint32_t out = 0;
    size_t n = K / 16;
    if (n) {
        __asm__ volatile (
            "vsetivli zero, 16, e8, m1, ta, ma\n\t"
            "vmv.v.i v24, 0\n\t"
            "1:\n\t"
            "vle8.v v8, (%[a])\n\t"
            "vle8.v v9, (%[b])\n\t"
            "addi %[a], %[a], 16\n\t"
            "addi %[b], %[b], 16\n\t"
            XS_ASM_VDOT16ACC_VV(v24, v8, v9)
            "addi %[n], %[n], -1\n\t"
            "bnez %[n], 1b\n\t"
            "vsetivli zero, 1, e32, m1, ta, ma\n\t"
            "vmv.x.s %[sum], v24\n\t"
            : [a] "+&r"(a), [b] "+&r"(b), [n] "+&r"(n), [sum] "=r"(out)
            :: "v8", "v9", "v24", "memory");
    }
    for (size_t i = 0; i < K % 16; ++i) out += (int32_t)a[i] * b[i];
    return (int32_t)out;
}

/* Share each x vector across four independent accumulators. */
static inline void xs_gemv_i8_vdot16acc(
    const int8_t *W, const int8_t *x, int32_t *y, size_t M, size_t K
) {
    size_t m = 0;
    if (!K) {
        for (; m < M; ++m) y[m] = 0;
        return;
    }
    for (; K >= 16 && M - m >= 4; m += 4) {
        const int8_t *w0 = W + m * K, *w1 = w0 + K, *w2 = w1 + K, *w3 = w2 + K;
        const int8_t *px = x;
        size_t n = K / 16;
        uint32_t r0, r1, r2, r3;
        __asm__ volatile (
            "vsetivli zero, 16, e8, m1, ta, ma\n\t"
            "vmv.v.i v24, 0\n\tvmv.v.i v25, 0\n\t"
            "vmv.v.i v26, 0\n\tvmv.v.i v27, 0\n\t"
            "1:\n\t"
            "vle8.v v2, (%[px])\n\t"
            "vle8.v v8, (%[w0])\n\tvle8.v v9, (%[w1])\n\t"
            "vle8.v v10, (%[w2])\n\tvle8.v v11, (%[w3])\n\t"
            "addi %[px], %[px], 16\n\t"
            XS_ASM_VDOT16ACC_VV(v24, v2, v8)
            "addi %[w0], %[w0], 16\n\t"
            XS_ASM_VDOT16ACC_VV(v25, v2, v9)
            "addi %[w1], %[w1], 16\n\t"
            XS_ASM_VDOT16ACC_VV(v26, v2, v10)
            "addi %[w2], %[w2], 16\n\t"
            XS_ASM_VDOT16ACC_VV(v27, v2, v11)
            "addi %[w3], %[w3], 16\n\t"
            "addi %[n], %[n], -1\n\tbnez %[n], 1b\n\t"
            "vsetivli zero, 1, e32, m1, ta, ma\n\t"
            "vmv.x.s %[r0], v24\n\tvmv.x.s %[r1], v25\n\t"
            "vmv.x.s %[r2], v26\n\tvmv.x.s %[r3], v27\n\t"
            : [px] "+&r"(px), [w0] "+&r"(w0), [w1] "+&r"(w1),
              [w2] "+&r"(w2), [w3] "+&r"(w3), [n] "+&r"(n),
              [r0] "=r"(r0), [r1] "=r"(r1), [r2] "=r"(r2), [r3] "=r"(r3)
            :: "v2", "v8", "v9", "v10", "v11", "v24", "v25", "v26", "v27", "memory");
        for (size_t i = 0; i < K % 16; ++i) {
            int32_t xi = px[i];
            r0 += w0[i] * xi;
            r1 += w1[i] * xi;
            r2 += w2[i] * xi;
            r3 += w3[i] * xi;
        }
        y[m] = (int32_t)r0;
        y[m+1] = (int32_t)r1;
        y[m+2] = (int32_t)r2;
        y[m+3] = (int32_t)r3;
    }
    for (; m < M; ++m) y[m] = xs_dot_i8_vdot16acc(W + m * K, x, K);
}

/*
 * 4-row tiled INT8 GEMV (y = W * x) with 2-row / 1-row and K-tail safety.
 * Uses 18/32 VPRs (v2-v3, v8-v15, v24-v31) in the 4-row fast path.
 */
static inline void xs_gemv_i8_vdotacc(
    const int8_t *W, const int8_t *x, int32_t *y, size_t M, size_t K
) {
    size_t m = 0;
    size_t k16 = K >> 4;
    size_t k_rem = K & 15u;

    for (; m + 4 <= M; m += 4) {
        const int8_t *w0 = W + m * K;
        const int8_t *w1 = w0 + K;
        const int8_t *w2 = w1 + K;
        const int8_t *w3 = w2 + K;
        const int8_t *px = x;
        uint32_t r0 = 0, r1 = 0, r2 = 0, r3 = 0;
        if (k16 > 0) {
            size_t n16 = k16;
            __asm__ volatile (
                "vsetivli zero, 16, e8, m1, ta, ma\n\t"
                "vle8.v   v2,  (%[px])\n\t"
                "vle8.v   v8,  (%[w0])\n\t"
                "vle8.v   v10, (%[w1])\n\t"
                "vle8.v   v12, (%[w2])\n\t"
                "vle8.v   v14, (%[w3])\n\t"
                "addi     %[px], %[px], 16\n\t"
                "addi     %[w0], %[w0], 16\n\t"
                "addi     %[w1], %[w1], 16\n\t"
                "addi     %[w2], %[w2], 16\n\t"
                "addi     %[w3], %[w3], 16\n\t"
                "vslidedown.vi v3,  v2,  8\n\t"
                "vslidedown.vi v9,  v8,  8\n\t"
                "vslidedown.vi v11, v10, 8\n\t"
                "vslidedown.vi v13, v12, 8\n\t"
                "vslidedown.vi v15, v14, 8\n\t"
                XS_ASM_VDOT_VV(v24, v2, v8)
                XS_ASM_VDOT_VV(v26, v2, v10)
                XS_ASM_VDOT_VV(v28, v2, v12)
                XS_ASM_VDOT_VV(v30, v2, v14)
                XS_ASM_VDOT_VV(v25, v3, v9)
                XS_ASM_VDOT_VV(v27, v3, v11)
                XS_ASM_VDOT_VV(v29, v3, v13)
                XS_ASM_VDOT_VV(v31, v3, v15)
                "addi     %[n], %[n], -1\n\t"
                "beqz     %[n], 2f\n\t"
                "1:\n\t"
                "vle8.v   v2,  (%[px])\n\t"
                "vle8.v   v8,  (%[w0])\n\t"
                "vle8.v   v10, (%[w1])\n\t"
                "vle8.v   v12, (%[w2])\n\t"
                "vle8.v   v14, (%[w3])\n\t"
                "addi     %[px], %[px], 16\n\t"
                "addi     %[w0], %[w0], 16\n\t"
                "addi     %[w1], %[w1], 16\n\t"
                "addi     %[w2], %[w2], 16\n\t"
                "addi     %[w3], %[w3], 16\n\t"
                "vslidedown.vi v3,  v2,  8\n\t"
                "vslidedown.vi v9,  v8,  8\n\t"
                "vslidedown.vi v11, v10, 8\n\t"
                "vslidedown.vi v13, v12, 8\n\t"
                "vslidedown.vi v15, v14, 8\n\t"
                XS_ASM_VDOTACC_VV(v24, v2, v8)
                XS_ASM_VDOTACC_VV(v26, v2, v10)
                XS_ASM_VDOTACC_VV(v28, v2, v12)
                XS_ASM_VDOTACC_VV(v30, v2, v14)
                XS_ASM_VDOTACC_VV(v25, v3, v9)
                XS_ASM_VDOTACC_VV(v27, v3, v11)
                XS_ASM_VDOTACC_VV(v29, v3, v13)
                XS_ASM_VDOTACC_VV(v31, v3, v15)
                "addi     %[n], %[n], -1\n\t"
                "bnez     %[n], 1b\n\t"
                "2:\n\t"
                "vsetivli zero, 1, e32, m1, ta, ma\n\t"
                "vadd.vv  v24, v24, v25\n\t"
                "vadd.vv  v26, v26, v27\n\t"
                "vadd.vv  v28, v28, v29\n\t"
                "vadd.vv  v30, v30, v31\n\t"
                "vmv.x.s  %[r0], v24\n\t"
                "vmv.x.s  %[r1], v26\n\t"
                "vmv.x.s  %[r2], v28\n\t"
                "vmv.x.s  %[r3], v30\n\t"
                : [w0] "+&r"(w0), [w1] "+&r"(w1), [w2] "+&r"(w2), [w3] "+&r"(w3),
                  [px] "+&r"(px), [n] "+&r"(n16),
                  [r0] "=r"(r0), [r1] "=r"(r1), [r2] "=r"(r2), [r3] "=r"(r3)
                :
                : "v2", "v3", "v8", "v9", "v10", "v11", "v12", "v13", "v14", "v15",
                  "v24", "v25", "v26", "v27", "v28", "v29", "v30", "v31", "memory"
            );
        }
        for (size_t k = 0; k < k_rem; k++) {
            int32_t xk = (int32_t)px[k];
            r0 += (int32_t)w0[k] * xk;
            r1 += (int32_t)w1[k] * xk;
            r2 += (int32_t)w2[k] * xk;
            r3 += (int32_t)w3[k] * xk;
        }
        y[m]     = r0;
        y[m + 1] = r1;
        y[m + 2] = r2;
        y[m + 3] = r3;
    }

    if (m + 2 <= M) {
        const int8_t *w0 = W + m * K;
        const int8_t *w1 = w0 + K;
        const int8_t *px = x;
        uint32_t r0 = 0, r1 = 0;
        if (k16 > 0) {
            size_t n16 = k16;
            __asm__ volatile (
                "vsetivli zero, 16, e8, m1, ta, ma\n\t"
                "vle8.v   v4,  (%[px])\n\t"
                "vle8.v   v8,  (%[w0])\n\t"
                "vle8.v   v10, (%[w1])\n\t"
                "addi     %[px], %[px], 16\n\t"
                "addi     %[w0], %[w0], 16\n\t"
                "addi     %[w1], %[w1], 16\n\t"
                "vslidedown.vi v5,  v4,  8\n\t"
                "vslidedown.vi v9,  v8,  8\n\t"
                "vslidedown.vi v11, v10, 8\n\t"
                XS_ASM_VDOT_VV(v24, v4, v8)
                XS_ASM_VDOT_VV(v26, v4, v10)
                XS_ASM_VDOT_VV(v25, v5, v9)
                XS_ASM_VDOT_VV(v27, v5, v11)
                "addi     %[n], %[n], -1\n\t"
                "beqz     %[n], 2f\n\t"
                "1:\n\t"
                "vle8.v   v4,  (%[px])\n\t"
                "vle8.v   v8,  (%[w0])\n\t"
                "vle8.v   v10, (%[w1])\n\t"
                "addi     %[px], %[px], 16\n\t"
                "addi     %[w0], %[w0], 16\n\t"
                "addi     %[w1], %[w1], 16\n\t"
                "vslidedown.vi v5,  v4,  8\n\t"
                "vslidedown.vi v9,  v8,  8\n\t"
                "vslidedown.vi v11, v10, 8\n\t"
                XS_ASM_VDOTACC_VV(v24, v4, v8)
                XS_ASM_VDOTACC_VV(v26, v4, v10)
                XS_ASM_VDOTACC_VV(v25, v5, v9)
                XS_ASM_VDOTACC_VV(v27, v5, v11)
                "addi     %[n], %[n], -1\n\t"
                "bnez     %[n], 1b\n\t"
                "2:\n\t"
                "vsetivli zero, 1, e32, m1, ta, ma\n\t"
                "vadd.vv  v24, v24, v25\n\t"
                "vadd.vv  v26, v26, v27\n\t"
                "vmv.x.s  %[r0], v24\n\t"
                "vmv.x.s  %[r1], v26\n\t"
                : [w0] "+&r"(w0), [w1] "+&r"(w1), [px] "+&r"(px), [n] "+&r"(n16),
                  [r0] "=r"(r0), [r1] "=r"(r1)
                :
                : "v4", "v5", "v8", "v9", "v10", "v11",
                  "v24", "v25", "v26", "v27", "memory"
            );
        }
        for (size_t k = 0; k < k_rem; k++) {
            int32_t xk = (int32_t)px[k];
            r0 += (int32_t)w0[k] * xk;
            r1 += (int32_t)w1[k] * xk;
        }
        y[m]     = r0;
        y[m + 1] = r1;
        m += 2;
    }

    if (m < M) {
        y[m] = xs_dot_i8_vdotacc(W + m * K, x, K);
    }
}

#ifdef __cplusplus
}
#endif

#endif /* XS_VDOT_H */
