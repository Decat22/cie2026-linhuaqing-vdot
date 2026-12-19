    .text
    .align 2

/*
 * CIE2026 Finals — INT8 GEMV kernels (M = 16, K = 64)
 *
 * Custom instruction encoding:
 *   vdot.vv vd, vs1, vs2
 *   funct7 = 0000001, funct3 = 000, opcode = 0001011 (custom-0)
 */
.macro CIE_ENABLE_VS
    li      t6, 1536
    csrs    mstatus, t6
.endm

.macro VDOT_VV vd, vs1, vs2
    .word   (1 << 25) | (\vs2 << 20) | (\vs1 << 15) | (0 << 12) | (\vd << 7) | 0x0b
.endm


/* ============================================================
 * cie_gemv_vdot(W, x, y, cycles, instret)
 *
 * a0 = const int8_t *W   (16 x 64 row-major)
 * a1 = const int8_t *x   (64)
 * a2 = int32_t      *y   (16)
 * a3 = uint64_t     *cycles
 * a4 = uint64_t     *instret
 *
 * Software-hardware co-design:
 *   - Preload x[0..63] into v1..v8 once across all 16 rows
 *   - Inside each row: 8 independent vdot.vv in e8,m1 (zero vsetivli
 *     toggling across tiles), followed by one switch to e32,m1 and
 *     a 3-level balanced vadd.vv tree reduction.
 * ============================================================ */
    .globl cie_gemv_vdot
    .type  cie_gemv_vdot, @function

cie_gemv_vdot:
    CIE_ENABLE_VS

    rdcycle     t0
    rdinstret   t1

    vsetivli    zero, 8, e8, m1, ta, ma

    /* Preload x[0..63] into v1..v8 */
    mv          t2, a1
    vle8.v      v1, (t2); addi t2, t2, 8
    vle8.v      v2, (t2); addi t2, t2, 8
    vle8.v      v3, (t2); addi t2, t2, 8
    vle8.v      v4, (t2); addi t2, t2, 8
    vle8.v      v5, (t2); addi t2, t2, 8
    vle8.v      v6, (t2); addi t2, t2, 8
    vle8.v      v7, (t2); addi t2, t2, 8
    vle8.v      v8, (t2)

    mv          t2, a0          /* W row pointer */
    mv          t3, a2          /* y output pointer */
    li          t4, 16          /* M = 16 rows */

.L_vdot_row:
    /* Load 64 bytes of W[m][0..63] into v9..v16 and issue 8 parallel vdot.vv */
    vle8.v      v9,  (t2); addi t2, t2, 8
    VDOT_VV     17, 1, 9
    vle8.v      v10, (t2); addi t2, t2, 8
    VDOT_VV     18, 2, 10
    vle8.v      v11, (t2); addi t2, t2, 8
    VDOT_VV     19, 3, 11
    vle8.v      v12, (t2); addi t2, t2, 8
    VDOT_VV     20, 4, 12
    vle8.v      v13, (t2); addi t2, t2, 8
    VDOT_VV     21, 5, 13
    vle8.v      v14, (t2); addi t2, t2, 8
    VDOT_VV     22, 6, 14
    vle8.v      v15, (t2); addi t2, t2, 8
    VDOT_VV     23, 7, 15
    vle8.v      v16, (t2); addi t2, t2, 8
    VDOT_VV     24, 8, 16

    /* Switch once per row to e32,m1 for tree reduction + store */
    vsetivli    zero, 1, e32, m1, ta, ma
    vadd.vv     v17, v17, v18
    vadd.vv     v19, v19, v20
    vadd.vv     v21, v21, v22
    vadd.vv     v23, v23, v24
    vadd.vv     v17, v17, v19
    vadd.vv     v21, v21, v23
    vadd.vv     v17, v17, v21
    vse32.v     v17, (t3)
    addi        t3, t3, 4

    addi        t4, t4, -1
    beqz        t4, .L_vdot_done
    vsetivli    zero, 8, e8, m1, ta, ma
    j           .L_vdot_row

.L_vdot_done:
    rdcycle     t5
    rdinstret   t6
    sub         t5, t5, t0
    sub         t6, t6, t1
    sd          t5, 0(a3)
    sd          t6, 0(a4)
    ret

    .size cie_gemv_vdot, .-cie_gemv_vdot


/* ============================================================
 * cie_gemv_rvv_baseline(W, x, y, cycles, instret)
 *
 * Amortized standard RVV baseline (no custom instruction):
 *   - Preload x[0..63] into v1..v8 once across all 16 rows
 *   - Inside each row: 8x vwmul.vv in e8,mf2 -> switch once to e16,m1
 *     -> 8x vwredsum.vs accumulating into INT32 -> store y[m]
 * ============================================================ */
    .globl cie_gemv_rvv_baseline
    .type  cie_gemv_rvv_baseline, @function

cie_gemv_rvv_baseline:
    CIE_ENABLE_VS

    rdcycle     t0
    rdinstret   t1

    vsetivli    zero, 8, e8, mf2, ta, ma

    /* Preload x[0..63] into v1..v8 */
    mv          t2, a1
    vle8.v      v1, (t2); addi t2, t2, 8
    vle8.v      v2, (t2); addi t2, t2, 8
    vle8.v      v3, (t2); addi t2, t2, 8
    vle8.v      v4, (t2); addi t2, t2, 8
    vle8.v      v5, (t2); addi t2, t2, 8
    vle8.v      v6, (t2); addi t2, t2, 8
    vle8.v      v7, (t2); addi t2, t2, 8
    vle8.v      v8, (t2)

    mv          t2, a0          /* W row pointer */
    mv          t3, a2          /* y output pointer */
    li          t4, 16          /* M = 16 rows */

.L_base_row:
    /* 8x widening INT8 -> INT16 multiplies in e8,mf2 */
    vle8.v      v9,  (t2); addi t2, t2, 8
    vwmul.vv    v17, v1, v9
    vle8.v      v10, (t2); addi t2, t2, 8
    vwmul.vv    v18, v2, v10
    vle8.v      v11, (t2); addi t2, t2, 8
    vwmul.vv    v19, v3, v11
    vle8.v      v12, (t2); addi t2, t2, 8
    vwmul.vv    v20, v4, v12
    vle8.v      v13, (t2); addi t2, t2, 8
    vwmul.vv    v21, v5, v13
    vle8.v      v14, (t2); addi t2, t2, 8
    vwmul.vv    v22, v6, v14
    vle8.v      v15, (t2); addi t2, t2, 8
    vwmul.vv    v23, v7, v15
    vle8.v      v16, (t2); addi t2, t2, 8
    vwmul.vv    v24, v8, v16

    /* Switch once to e16,m1 and widen-reduce all 8 tiles into INT32 */
    vsetivli    zero, 8, e16, m1, ta, ma
    vmv.v.i     v25, 0
    vwredsum.vs v26, v17, v25
    vwredsum.vs v25, v18, v26
    vwredsum.vs v26, v19, v25
    vwredsum.vs v25, v20, v26
    vwredsum.vs v26, v21, v25
    vwredsum.vs v25, v22, v26
    vwredsum.vs v26, v23, v25
    vwredsum.vs v25, v24, v26

    vsetivli    zero, 1, e32, m1, ta, ma
    vse32.v     v25, (t3)
    addi        t3, t3, 4

    addi        t4, t4, -1
    beqz        t4, .L_base_done
    vsetivli    zero, 8, e8, mf2, ta, ma
    j           .L_base_row

.L_base_done:
    rdcycle     t5
    rdinstret   t6
    sub         t5, t5, t0
    sub         t6, t6, t1
    sd          t5, 0(a3)
    sd          t6, 0(a4)
    ret

    .size cie_gemv_rvv_baseline, .-cie_gemv_rvv_baseline
