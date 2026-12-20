#ifndef XS_VDOT_H
#define XS_VDOT_H

/*
 * CIE2026 XiangShan Kunminghu V2 Custom Vector INT8 Dot-Product Intrinsics
 *
 * Supported Custom-0 (opcode = 0x0b, funct3 = 0x0, vm = 1 unmasked) ISA:
 *   1. vdot.vv    vd, vs2, vs1  (funct7 = 0x01)
 *      vd[31:0]   = sum_{i=0..7} sext8(vs1.byte[i]) * sext8(vs2.byte[i])
 *      vd[127:32] = 0
 *
 *   2. vdotacc.vv vd, vs2, vs1  (funct7 = 0x03)
 *      vd[31:0]   = (old_vd[31:0] + sum_{i=0..7} sext8(vs1.byte[i]) * sext8(vs2.byte[i])) mod 2^32
 *      vd[127:32] = 0
 *
 * Dynamic Legality Contract (enforced identically in XiangShan RTL & NEMU):
 *   - mstatus.VS != Off, vtype.vill == 0, vstart == 0, vm == 1
 *   - SEW == e8, LMUL in {m1, mf2}, vl >= 8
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
#endif /* __riscv_vector */

/*
 * High-level C-callable INT8 dot-product kernels (K multiple of 16, K >= 16)
 */
static inline int32_t xs_dot_i8_rvv(const int8_t *a, const int8_t *b, size_t K) {
    int32_t out = 0;
    size_t chunks8 = K >> 3;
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
        "vmv.v.i  v12, 0\n\t"
        "vwredsum.vs v24, v10, v24\n\t"
        "addi     %[n], %[n], -1\n\t"
        "bnez     %[n], 1b\n\t"
        "vsetivli zero, 1, e32, m1, ta, ma\n\t"
        "vmv.x.s  %[res], v24\n\t"
        : [pa] "+r"(a), [pb] "+r"(b), [n] "+r"(chunks8), [res] "=r"(out)
        :
        : "v8", "v9", "v10", "v11", "v12", "v24", "memory"
    );
    return out;
}

static inline int32_t xs_dot_i8_vdot(const int8_t *a, const int8_t *b, size_t K) {
    int32_t out = 0;
    size_t chunks16 = K >> 4;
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
        : [pa] "+r"(a), [pb] "+r"(b), [n] "+r"(chunks16), [res] "=r"(out)
        :
        : "v8", "v9", "v10", "v11", "v12", "v13", "v24", "memory"
    );
    return out;
}

static inline int32_t xs_dot_i8_vdotacc(const int8_t *a, const int8_t *b, size_t K) {
    int32_t out = 0;
    size_t chunks16 = K >> 4;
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
        : [pa] "+r"(a), [pb] "+r"(b), [n] "+r"(chunks16), [res] "=r"(out)
        :
        : "v8", "v9", "v10", "v11", "v24", "v25", "memory"
    );
    return out;
}

static inline void xs_gemv_i8_vdotacc(
    const int8_t *W, const int8_t *x, int32_t *y, size_t M, size_t K
) {
    for (size_t m = 0; m < M; m += 2) {
        const int8_t *w0 = W + m * K;
        const int8_t *w1 = w0 + K;
        const int8_t *px = x;
        size_t n16 = K >> 4;
        int32_t r0, r1;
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
            : [w0] "+r"(w0), [w1] "+r"(w1), [px] "+r"(px), [n] "+r"(n16),
              [r0] "=r"(r0), [r1] "=r"(r1)
            :
            : "v4", "v5", "v8", "v9", "v10", "v11",
              "v24", "v25", "v26", "v27", "memory"
        );
        y[m]     = r0;
        y[m + 1] = r1;
    }
}

#ifdef __cplusplus
}
#endif

#endif /* XS_VDOT_H */
