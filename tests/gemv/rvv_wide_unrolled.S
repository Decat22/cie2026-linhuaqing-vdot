/* Fair Strong Standard RVV 1.0 16x64 INT8 GEMV Baseline
 * Uses identical vl4re8.v whole-register loads and full loop unrolling
 * with e8,m4 widening multiply + e16,m8 widening reduction (64 MACs/row).
 */
    .text
    .balign 64

.macro RVV_PAIR_ROW acc0, acc1, p0, p1
    vsetvli t2, zero, e8, m4, ta, ma
    vl4re8.v v8, (\p0)
    vwmul.vv v16, v8, v0
    vl4re8.v v8, (\p1)
    vwmul.vv v24, v8, v0
    vsetvli zero, zero, e16, m8, ta, ma
    vwredsum.vs v\acc0, v16, v14
    vwredsum.vs v\acc1, v24, v14
.endm

    .globl cie_gemv_rvv_wide_unrolled
    .type cie_gemv_rvv_wide_unrolled,@function
cie_gemv_rvv_wide_unrolled:
    li t6, 1536
    csrs mstatus, t6
    rdcycle t0
    rdinstret t1

    vsetivli zero, 1, e32, m1, ta, ma
    vmv.s.x v14, zero
    vl4re8.v v0, (a1)

    addi a5, a0, 64
    .rept 8
    RVV_PAIR_ROW 12, 13, a0, a5
    addi a0, a0, 128
    addi a5, a5, 128
    vsetivli zero, 1, e32, m1, ta, ma
    vse32.v v12, (a2)
    addi a2, a2, 4
    vse32.v v13, (a2)
    addi a2, a2, 4
    .endr

    rdcycle t5
    rdinstret t6
    sub t5, t5, t0
    sub t6, t6, t1
    sd t5, 0(a3)
    sd t6, 0(a4)
    ret
    .size cie_gemv_rvv_wide_unrolled, .-cie_gemv_rvv_wide_unrolled
