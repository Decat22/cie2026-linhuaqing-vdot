    .text
    .align 2

/*
 * CIE2026 Phase3.4 — single-instruction LATENCY measurement
 *
 * ============================================================
 * 为什么需要这一组实验
 * ============================================================
 *
 * Phase3.3 的 compute benchmark 测的是【吞吐】：
 *
 *   custom   : 269 cycles / 256 次 = 1.051 cycles/op
 *   baseline : 1283 cycles / 256 次 = 5.012 cycles/op
 *
 * 那 256 次迭代之间【没有真依赖】——每次写的都是 v10 / v14，
 * 是 WAW，乱序核心用寄存器重命名直接消掉，不需要等上一次算完。
 * 所以 5.012 是"功能单元被占用多少拍"，不是"一次点积要多少拍"。
 *
 * 评分表第 6 项要求的是【延迟】对比。要测延迟，必须构造真 RAW
 * 依赖链：让每一次计算读到自己上一次的结果。
 *
 * ============================================================
 * 差分法：how to isolate the latency of one instruction
 * ============================================================
 *
 * 直接测"链"会把 vadd 的延迟也加进去，所以做三次实验再相减：
 *
 *   probe A : 只链 vadd.vv
 *             每迭代 = L(vadd)
 *
 *   probe B : 链 vdot + vadd
 *             每迭代 = L(vdot) + L(vadd)
 *
 *   probe C : 链 (vwmul + vwredsum) + vadd
 *             每迭代 = L(vwmul) + L(vwredsum) + L(vadd)
 *
 * 于是：
 *
 *   L(vdot)                  = B - A
 *   L(vwmul) + L(vwredsum)   = C - A
 *
 * 两者相除就是【单指令延迟加速比】。
 *
 * 注意：probe C 里的 vsetivli / vmv.v.i 不在算术关键路径上
 * （它们不产生 v14），它们占用的是发射槽，属于吞吐成本。
 * 所以 C - A 是纯粹的算术延迟，这正是要报的数。
 *
 * ============================================================
 * 与 Phase3.3 的关系（不要混）
 * ============================================================
 *
 *   Phase3.3  5.01 vs 1.05 cycles/op  -> 吞吐，来自指令数 5 压到 1
 *   Phase3.4  C-A   vs B-A            -> 延迟，来自数据通路本身
 *
 * 两个数是两个维度，可以同时报，不能互相替代。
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
     * 乱序核心无法重叠，每迭代正好等于 vadd 的延迟。
     */
    .rept 256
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
 * 每迭代 = L(vdot) + L(vadd)
 */
    .globl cie_lat_vdot_chain_256
    .type  cie_lat_vdot_chain_256, @function

cie_lat_vdot_chain_256:
    CIE_ENABLE_VS

    vsetivli    zero, 8, e8, m1, ta, ma
    vle8.v      v8, (a0)
    vle8.v      v9, (a1)

    rdcycle     t0

    .rept 256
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
 * 每迭代 = L(vwmul) + L(vwredsum) + L(vadd)
 */
    .globl cie_lat_baseline_chain_256
    .type  cie_lat_baseline_chain_256, @function

cie_lat_baseline_chain_256:
    CIE_ENABLE_VS

    vsetivli    zero, 8, e8, mf2, ta, ma
    vle8.v      v8, (a0)
    vle8.v      v9, (a1)

    rdcycle     t0

    .rept 256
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
