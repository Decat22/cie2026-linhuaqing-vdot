    .text
    .align 2

/*
 * Three 32-iteration RAW chains. Compare (C-A)/(B-A) using whole
 * rdcycle intervals. Equal boundary costs cancel in each difference.
 * Configuration, issue and scheduling effects may remain.
 */

.macro CIE_ENABLE_VS
    li      t6, 1536
    csrs    mstatus, t6
.endm


/* ============================================================
 * probe A — pure vadd.vv dependent chain
 * ============================================================
 *
 * a0 = int8_t A[16]
 * a1 = int8_t B[16]
 * a2 = uint64_t *cycles
 * a3 = int32_t  *result
 */
    .globl cie_lat_vadd_chain_256
    .type  cie_lat_vadd_chain_256, @function

cie_lat_vadd_chain_256:
    CIE_ENABLE_VS

    vsetivli    zero, 8, e8, m1, ta, ma
    vle8.v      v8, (a0)
    vle8.v      v9, (a1)
    vmv.v.v     v10, v8

    rdcycle     t0

    /*
     * v10 = v10 + v9
     *
     * 真 RAW：每次读的 v10 就是上一次写的 v10。
     */
    .rept 32
    vadd.vv     v10, v10, v9
    .endr

    rdcycle     t3
    sub         t3, t3, t0
    sd          t3, 0(a2)

    /* vl=1：结果缓冲是单个 int32_t（4 字节），vl=4 会越界写 16 字节 */
    vsetivli    zero, 1, e32, m1, ta, ma
    vse32.v     v10, (a3)
    ret

    .size cie_lat_vadd_chain_256, .-cie_lat_vadd_chain_256


/* ============================================================
 * probe B — custom vdot.vv dependent chain
 * ============================================================
 *
 * 链的形状：
 *
 *   v8 --vdot--> v10 --vadd--> v8 --vdot--> v10 --> ...
 *
 */
    .globl cie_lat_vdot_chain_256
    .type  cie_lat_vdot_chain_256, @function

cie_lat_vdot_chain_256:
    CIE_ENABLE_VS

    vsetivli    zero, 8, e8, m1, ta, ma
    vle8.v      v8, (a0)
    vle8.v      v9, (a1)

    rdcycle     t0

    .rept 32
    /* v10 = vdot(v8, v9) : custom-0, fuOpType 0x0e0 */
    .word       0x0294050b
    /* v8 = v8 + v10 : closes the RAW chain on the next vdot */
    vadd.vv     v8, v8, v10
    .endr

    rdcycle     t3
    sub         t3, t3, t0
    sd          t3, 0(a2)

    vsetivli    zero, 1, e32, m1, ta, ma
    vse32.v     v10, (a3)
    ret

    .size cie_lat_vdot_chain_256, .-cie_lat_vdot_chain_256


/* ============================================================
 * probe C — standard RVV baseline dependent chain
 * ============================================================
 *
 * 链的形状：
 *
 *   v8 --vwmul--> v10 --vwredsum--> v14 --vadd--> v8 --> ...
 *
 */
    .globl cie_lat_baseline_chain_256
    .type  cie_lat_baseline_chain_256, @function

cie_lat_baseline_chain_256:
    CIE_ENABLE_VS

    vsetivli    zero, 8, e8, mf2, ta, ma
    vle8.v      v8, (a0)
    vle8.v      v9, (a1)

    rdcycle     t0

    .rept 32
    vwmul.vv    v10, v8, v9
    vsetivli    zero, 8, e16, m1, ta, ma
    vmv.v.i     v12, 0
    vwredsum.vs v14, v10, v12
    vsetivli    zero, 8, e8, mf2, ta, ma
    /* closes the RAW chain back onto v8 */
    vadd.vv     v8, v8, v14
    .endr

    rdcycle     t3
    sub         t3, t3, t0
    sd          t3, 0(a2)

    vsetivli    zero, 1, e32, m1, ta, ma
    vse32.v     v14, (a3)
    ret

    .size cie_lat_baseline_chain_256, .-cie_lat_baseline_chain_256


/* ============================================================
 * Warm-up versions (16 iterations) — 不计入测量
 * ============================================================
 */

    .globl cie_lat_vadd_warmup
    .type  cie_lat_vadd_warmup, @function
cie_lat_vadd_warmup:
    CIE_ENABLE_VS
    vsetivli    zero, 8, e8, m1, ta, ma
    vle8.v      v8, (a0)
    vle8.v      v9, (a1)
    vmv.v.v     v10, v8
    .rept 16
    vadd.vv     v10, v10, v9
    .endr
    /* vl=1：结果缓冲是单个 int32_t（4 字节），vl=4 会越界写 16 字节 */
    vsetivli    zero, 1, e32, m1, ta, ma
    vse32.v     v10, (a2)
    ret
    .size cie_lat_vadd_warmup, .-cie_lat_vadd_warmup

    .globl cie_lat_vdot_warmup
    .type  cie_lat_vdot_warmup, @function
cie_lat_vdot_warmup:
    CIE_ENABLE_VS
    vsetivli    zero, 8, e8, m1, ta, ma
    vle8.v      v8, (a0)
    vle8.v      v9, (a1)
    .rept 16
    .word       0x0294050b
    vadd.vv     v8, v8, v10
    .endr
    vsetivli    zero, 1, e32, m1, ta, ma
    vse32.v     v10, (a2)
    ret
    .size cie_lat_vdot_warmup, .-cie_lat_vdot_warmup

    .globl cie_lat_baseline_warmup
    .type  cie_lat_baseline_warmup, @function
cie_lat_baseline_warmup:
    CIE_ENABLE_VS
    vsetivli    zero, 8, e8, mf2, ta, ma
    vle8.v      v8, (a0)
    vle8.v      v9, (a1)
    .rept 16
    vwmul.vv    v10, v8, v9
    vsetivli    zero, 8, e16, m1, ta, ma
    vmv.v.i     v12, 0
    vwredsum.vs v14, v10, v12
    vsetivli    zero, 8, e8, mf2, ta, ma
    vadd.vv     v8, v8, v14
    .endr
    vsetivli    zero, 1, e32, m1, ta, ma
    vse32.v     v14, (a2)
    ret
    .size cie_lat_baseline_warmup, .-cie_lat_baseline_warmup


/* ============================================================
 * probe D — vdotacc.vv self-accumulation RAW chain (old_vd -> vd)
 * ============================================================ */
    .globl cie_lat_vdotacc_warmup
    .type  cie_lat_vdotacc_warmup, @function
cie_lat_vdotacc_warmup:
    CIE_ENABLE_VS
    vsetivli    zero, 8, e8, m1, ta, ma
    vle8.v      v8, (a0)
    vle8.v      v9, (a1)
    .word       0x0294050b
    .rept 16
    .word       0x0694050b
    .endr
    vsetivli    zero, 1, e32, m1, ta, ma
    vse32.v     v10, (a2)
    ret
    .size cie_lat_vdotacc_warmup, .-cie_lat_vdotacc_warmup

    .globl cie_lat_vdotacc_chain_256
    .type  cie_lat_vdotacc_chain_256, @function
cie_lat_vdotacc_chain_256:
    CIE_ENABLE_VS
    vsetivli    zero, 8, e8, m1, ta, ma
    vle8.v      v8, (a0)
    vle8.v      v9, (a1)
    .word       0x0294050b
    rdcycle     t0
    .rept 32
    .word       0x0694050b
    .endr
    rdcycle     t3
    sub         t3, t3, t0
    sd          t3, 0(a2)
    vsetivli    zero, 1, e32, m1, ta, ma
    vse32.v     v10, (a3)
    ret
    .size cie_lat_vdotacc_chain_256, .-cie_lat_vdotacc_chain_256


/* ============================================================
 * probe E — vdot16acc.vv self-accumulation RAW chain (old_vd -> vd)
 * ============================================================ */
    .globl cie_lat_vdot16acc_warmup
    .type  cie_lat_vdot16acc_warmup, @function
cie_lat_vdot16acc_warmup:
    CIE_ENABLE_VS
    vsetivli    zero, 16, e8, m1, ta, ma
    vle8.v      v8, (a0)
    vle8.v      v9, (a1)
    .word       0x0a94050b
    .rept 16
    .word       0x0e94050b
    .endr
    vsetivli    zero, 1, e32, m1, ta, ma
    vse32.v     v10, (a2)
    ret
    .size cie_lat_vdot16acc_warmup, .-cie_lat_vdot16acc_warmup

    .globl cie_lat_vdot16acc_chain_256
    .type  cie_lat_vdot16acc_chain_256, @function
cie_lat_vdot16acc_chain_256:
    CIE_ENABLE_VS
    vsetivli    zero, 16, e8, m1, ta, ma
    vle8.v      v8, (a0)
    vle8.v      v9, (a1)
    .word       0x0a94050b
    rdcycle     t0
    .rept 32
    .word       0x0e94050b
    .endr
    rdcycle     t3
    sub         t3, t3, t0
    sd          t3, 0(a2)
    vsetivli    zero, 1, e32, m1, ta, ma
    vse32.v     v10, (a3)
    ret
    .size cie_lat_vdot16acc_chain_256, .-cie_lat_vdot16acc_chain_256
