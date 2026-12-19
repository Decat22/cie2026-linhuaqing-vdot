    .text
    .align 2

/*
 * CIE2026 Finals — Three-Tier Edge-LLM INT8 GEMV Benchmark (M = 16, K = 64)
 *
 * Compares three mathematically identical kernels on Kunminghu V2:
 *   1. cie_gemv_rvv_naive : Direct application of Phase-3 5-instruction RVV
 *                           dot8 sequence across 16 x 8 tiles.
 *   2. cie_gemv_rvv_tiled : Heavily hand-optimized RVV 1.0 baseline (activation
 *                           stationary, 2-row register tiling, 4-way staggered
 *                           pointers, dual-row interleaved vwredsum.vs).
 *   3. cie_gemv_vdot      : Hardware-software co-designed vdot.vv kernel:
 *                           exploits vdot.vv's upper-half-ignore contract to
 *                           keep vl=16,e8,m1 for full 128-bit vle8.v loads,
 *                           co-schedules Vldu + VPermU (vslidedown.vi) + VIMacU,
 *                           and uses 2-row interleaved tree reduction on VialuF.
 */
.macro CIE_ENABLE_VS
    li      t6, 1536
    csrs    mstatus, t6
.endm

.macro VDOT_VV vd, vs1, vs2
    .word   (1 << 25) | (\vs2 << 20) | (\vs1 << 15) | (0 << 12) | (\vd << 7) | 0x0b
.endm


/* ============================================================
 * 1. cie_gemv_vdot(W, x, y, cycles, instret)
 *    Full 128-bit vle8.v (vl=16) + VPermU vslidedown.vi + 2-row tiled vdot.vv
 * ============================================================ */
    .globl cie_gemv_vdot
    .type  cie_gemv_vdot, @function

cie_gemv_vdot:
    CIE_ENABLE_VS

    rdcycle     t0
    rdinstret   t1

    /* Keep vl=16, e8, m1 so every vle8.v transfers a full 128-bit (2-tile) line */
    vsetivli    zero, 16, e8, m1, ta, ma

    /* Preload x[0..63] into v1..v8 using 4x 128-bit loads + 4x vslidedown.vi */
    mv          t2, a1
    addi        t4, a1, 16
    addi        a5, a1, 32
    addi        a6, a1, 48
    vle8.v      v1, (t2)
    vle8.v      v3, (t4)
    vle8.v      v5, (a5)
    vle8.v      v7, (a6)
    vslidedown.vi v2, v1, 8
    vslidedown.vi v4, v3, 8
    vslidedown.vi v6, v5, 8
    vslidedown.vi v8, v7, 8

    /* 4-way staggered 128-bit row pointers (+64 stride = 1 full row!) */
    mv          t2, a0
    addi        t4, a0, 16
    addi        a5, a0, 32
    addi        a6, a0, 48
    mv          t3, a2
    addi        t5, a2, 4
    li          a7, 8           /* 8 pairs of rows = 16 rows */

.L_vdot_pair:
    /* Row 2r: 4x 128-bit loads (64B) -> 4x vslidedown -> 8x vdot.vv */
    vle8.v      v9,  (t2)
    vle8.v      v11, (t4)
    vle8.v      v13, (a5)
    vle8.v      v15, (a6)
    addi        t2, t2, 64
    addi        t4, t4, 64
    addi        a5, a5, 64
    addi        a6, a6, 64
    vslidedown.vi v10, v9,  8
    vslidedown.vi v12, v11, 8
    vslidedown.vi v14, v13, 8
    vslidedown.vi v16, v15, 8
    VDOT_VV     9,  1, 9
    VDOT_VV     10, 2, 10
    VDOT_VV     11, 3, 11
    VDOT_VV     12, 4, 12
    VDOT_VV     13, 5, 13
    VDOT_VV     14, 6, 14
    VDOT_VV     15, 7, 15
    VDOT_VV     16, 8, 16

    /* Row 2r+1: 4x 128-bit loads (64B) -> 4x vslidedown -> 8x vdot.vv */
    vle8.v      v17, (t2)
    vle8.v      v19, (t4)
    vle8.v      v21, (a5)
    vle8.v      v23, (a6)
    addi        t2, t2, 64
    addi        t4, t4, 64
    addi        a5, a5, 64
    addi        a6, a6, 64
    vslidedown.vi v18, v17, 8
    vslidedown.vi v20, v19, 8
    vslidedown.vi v22, v21, 8
    vslidedown.vi v24, v23, 8
    VDOT_VV     17, 1, 17
    VDOT_VV     18, 2, 18
    VDOT_VV     19, 3, 19
    VDOT_VV     20, 4, 20
    VDOT_VV     21, 5, 21
    VDOT_VV     22, 6, 22
    VDOT_VV     23, 7, 23
    VDOT_VV     24, 8, 24

    /* Dual-row interleaved tree reduction in e32,m1 */
    vsetivli    zero, 1, e32, m1, ta, ma
    vadd.vv     v9,  v9,  v10
    vadd.vv     v17, v17, v18
    vadd.vv     v11, v11, v12
    vadd.vv     v19, v19, v20
    vadd.vv     v13, v13, v14
    vadd.vv     v21, v21, v22
    vadd.vv     v15, v15, v16
    vadd.vv     v23, v23, v24

    vadd.vv     v9,  v9,  v11
    vadd.vv     v17, v17, v19
    vadd.vv     v13, v13, v15
    vadd.vv     v21, v21, v23

    vadd.vv     v9,  v9,  v13
    vadd.vv     v17, v17, v21
    vse32.v     v9,  (t3)
    vse32.v     v17, (t5)
    addi        t3, t3, 8
    addi        t5, t5, 8

    addi        a7, a7, -1
    beqz        a7, .L_vdot_done
    vsetivli    zero, 16, e8, m1, ta, ma
    j           .L_vdot_pair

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
 * 2. cie_gemv_rvv_tiled(W, x, y, cycles, instret)
 *    Hand-optimized 2-row register-tiled standard RVV 1.0 baseline
 * ============================================================ */
    .globl cie_gemv_rvv_tiled
    .type  cie_gemv_rvv_tiled, @function

cie_gemv_rvv_tiled:
    CIE_ENABLE_VS

    rdcycle     t0
    rdinstret   t1

    vsetivli    zero, 8, e8, mf2, ta, ma

    mv          t2, a1
    addi        t4, a1, 8
    addi        a5, a1, 16
    addi        a6, a1, 24
    vle8.v      v1, (t2)
    vle8.v      v2, (t4)
    vle8.v      v3, (a5)
    vle8.v      v4, (a6)
    addi        t2, t2, 32
    addi        t4, t4, 32
    addi        a5, a5, 32
    addi        a6, a6, 32
    vle8.v      v5, (t2)
    vle8.v      v6, (t4)
    vle8.v      v7, (a5)
    vle8.v      v8, (a6)

    mv          t2, a0
    addi        t4, a0, 8
    addi        a5, a0, 16
    addi        a6, a0, 24
    mv          t3, a2
    addi        t5, a2, 4
    li          a7, 8

.L_base_pair:
    vle8.v      v28, (t2)
    vle8.v      v29, (t4)
    vle8.v      v30, (a5)
    vle8.v      v31, (a6)
    addi        t2, t2, 32
    addi        t4, t4, 32
    addi        a5, a5, 32
    addi        a6, a6, 32
    vwmul.vv    v9,  v1, v28
    vwmul.vv    v10, v2, v29
    vwmul.vv    v11, v3, v30
    vwmul.vv    v12, v4, v31

    vle8.v      v28, (t2)
    vle8.v      v29, (t4)
    vle8.v      v30, (a5)
    vle8.v      v31, (a6)
    addi        t2, t2, 32
    addi        t4, t4, 32
    addi        a5, a5, 32
    addi        a6, a6, 32
    vwmul.vv    v13, v5, v28
    vwmul.vv    v14, v6, v29
    vwmul.vv    v15, v7, v30
    vwmul.vv    v16, v8, v31

    vle8.v      v28, (t2)
    vle8.v      v29, (t4)
    vle8.v      v30, (a5)
    vle8.v      v31, (a6)
    addi        t2, t2, 32
    addi        t4, t4, 32
    addi        a5, a5, 32
    addi        a6, a6, 32
    vwmul.vv    v17, v1, v28
    vwmul.vv    v18, v2, v29
    vwmul.vv    v19, v3, v30
    vwmul.vv    v20, v4, v31

    vle8.v      v28, (t2)
    vle8.v      v29, (t4)
    vle8.v      v30, (a5)
    vle8.v      v31, (a6)
    addi        t2, t2, 32
    addi        t4, t4, 32
    addi        a5, a5, 32
    addi        a6, a6, 32
    vwmul.vv    v21, v5, v28
    vwmul.vv    v22, v6, v29
    vwmul.vv    v23, v7, v30
    vwmul.vv    v24, v8, v31

    vsetivli    zero, 8, e16, m1, ta, ma
    vmv.v.i     v25, 0
    vmv.v.i     v27, 0
    vwredsum.vs v26, v9,  v25
    vwredsum.vs v28, v17, v27
    vwredsum.vs v25, v10, v26
    vwredsum.vs v27, v18, v28
    vwredsum.vs v26, v11, v25
    vwredsum.vs v28, v19, v27
    vwredsum.vs v25, v12, v26
    vwredsum.vs v27, v20, v28
    vwredsum.vs v26, v13, v25
    vwredsum.vs v28, v21, v27
    vwredsum.vs v25, v14, v26
    vwredsum.vs v27, v22, v28
    vwredsum.vs v26, v15, v25
    vwredsum.vs v28, v23, v27
    vwredsum.vs v25, v16, v26
    vwredsum.vs v27, v24, v28

    vsetivli    zero, 1, e32, m1, ta, ma
    vse32.v     v25, (t3)
    vse32.v     v27, (t5)
    addi        t3, t3, 8
    addi        t5, t5, 8

    addi        a7, a7, -1
    beqz        a7, .L_base_done
    vsetivli    zero, 8, e8, mf2, ta, ma
    j           .L_base_pair

.L_base_done:
    rdcycle     t5
    rdinstret   t6
    sub         t5, t5, t0
    sub         t6, t6, t1
    sd          t5, 0(a3)
    sd          t6, 0(a4)
    ret

    .size cie_gemv_rvv_tiled, .-cie_gemv_rvv_tiled


/* ============================================================
 * 3. cie_gemv_rvv_naive(W, x, y, cycles, instret)
 *    Direct tile-by-tile Phase-3 5-instruction RVV baseline
 * ============================================================ */
    .globl cie_gemv_rvv_naive
    .type  cie_gemv_rvv_naive, @function

cie_gemv_rvv_naive:
    CIE_ENABLE_VS

    rdcycle     t0
    rdinstret   t1

    mv          t2, a0          /* W pointer */
    mv          t3, a2          /* y pointer */
    li          a7, 16          /* 16 rows */

.L_naive_row:
    mv          t4, a1          /* x pointer */
    vsetivli    zero, 1, e32, m1, ta, ma
    vmv.v.i     v25, 0          /* row INT32 accumulator = 0 */
    li          a6, 8           /* 8 tiles per row */

.L_naive_tile:
    vsetivli    zero, 8, e8, mf2, ta, ma
    vle8.v      v8,  (t2)
    vle8.v      v9,  (t4)
    addi        t2, t2, 8
    addi        t4, t4, 8
    vwmul.vv    v10, v8, v9
    vsetivli    zero, 8, e16, m1, ta, ma
    vmv.v.i     v12, 0
    vwredsum.vs v14, v10, v12
    vsetivli    zero, 1, e32, m1, ta, ma
    vadd.vv     v25, v25, v14
    addi        a6, a6, -1
    bnez        a6, .L_naive_tile

    vse32.v     v25, (t3)
    addi        t3, t3, 4
    addi        a7, a7, -1
    bnez        a7, .L_naive_row

    rdcycle     t5
    rdinstret   t6
    sub         t5, t5, t0
    sub         t6, t6, t1
    sd          t5, 0(a3)
    sd          t6, 0(a4)
    ret

    .size cie_gemv_rvv_naive, .-cie_gemv_rvv_naive
