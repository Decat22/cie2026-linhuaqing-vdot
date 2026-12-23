    .text
    .balign 64

/*
 * CIE2026 Phase3.3 VDOT performance benchmark
 *
 * Architectural operation:
 *
 *   sum(a[i] * b[i]), i=0..7 or 0..15
 *
 * signed INT8 inputs -> signed INT32 result
 *
 * Measured block size:
 *   256 statically-unrolled operations
 *
 * No loop branches exist inside measured regions.
 */

.macro CIE_ENABLE_VS
    li      t6, 1536
    csrs    mstatus, t6
.endm


/* ============================================================
 * Compute-only custom benchmark, 256 operations
 * ============================================================
 *
 * a0 = A
 * a1 = B
 * a2 = output
 * a3 = cycle delta pointer
 * a4 = instret delta pointer
 */
    .balign 64
    .globl cie_custom_compute_256
    .type  cie_custom_compute_256, @function

cie_custom_compute_256:
    CIE_ENABLE_VS

    /*
     * Input setup is deliberately outside the measured region.
     */
    vsetivli zero, 8, e8, m1, ta, ma
    vle8.v      v8, (a0)
    vle8.v      v9, (a1)

    rdcycle     t0
    rdinstret   t1

    .rept 256
    .word 0x0294050b
    .endr

    rdinstret   t2
    rdcycle     t3

    sub         t3, t3, t0
    sub         t2, t2, t1

    sd          t3, 0(a3)
    sd          t2, 0(a4)

    /*
     * Result extraction is outside the measured region.
     */
    vsetivli zero, 1, e32, m1, ta, ma
    vse32.v     v10, (a2)

    ret

    .size cie_custom_compute_256, .-cie_custom_compute_256


/* ============================================================
 * Compute-only standard RVV baseline, 256 operations
 * ============================================================
 */
    .balign 64
    .globl cie_baseline_compute_256
    .type  cie_baseline_compute_256, @function

cie_baseline_compute_256:
    CIE_ENABLE_VS

    /*
     * Source loading is outside the measured region.
     */
    vsetivli zero, 8, e8, mf2, ta, ma
    vle8.v      v8, (a0)
    vle8.v      v9, (a1)

    rdcycle     t0
    rdinstret   t1

    /*
     * Each repeated block begins and ends in the same
     * e8,mf2 state, making every invocation equivalent.
     */
    .rept 256
    vwmul.vv    v10, v8, v9
    vsetivli    zero, 8, e16, m1, ta, ma
    vmv.v.i     v12, 0
    vwredsum.vs v14, v10, v12
    vsetivli    zero, 8, e8, mf2, ta, ma
    .endr

    rdinstret   t2
    rdcycle     t3

    sub         t3, t3, t0
    sub         t2, t2, t1

    sd          t3, 0(a3)
    sd          t2, 0(a4)

    vsetivli zero, 1, e32, m1, ta, ma
    vse32.v     v14, (a2)

    ret

    .size cie_baseline_compute_256, .-cie_baseline_compute_256


/* ============================================================
 * End-to-end custom benchmark, 256 operations
 * ============================================================
 */
    .balign 64
    .globl cie_custom_e2e_256
    .type  cie_custom_e2e_256, @function

cie_custom_e2e_256:
    CIE_ENABLE_VS

    rdcycle     t0
    rdinstret   t1

    .rept 256
    vsetivli zero, 8, e8, m1, ta, ma
    vle8.v      v8, (a0)
    vle8.v      v9, (a1)
    .word       0x0294050b
    vsetivli    zero, 1, e32, m1, ta, ma
    vse32.v     v10, (a2)
    .endr

    rdinstret   t2
    rdcycle     t3

    sub         t3, t3, t0
    sub         t2, t2, t1

    sd          t3, 0(a3)
    sd          t2, 0(a4)

    ret

    .size cie_custom_e2e_256, .-cie_custom_e2e_256


/* ============================================================
 * End-to-end standard RVV baseline, 256 operations
 * ============================================================
 */
    .balign 64
    .globl cie_baseline_e2e_256
    .type  cie_baseline_e2e_256, @function

cie_baseline_e2e_256:
    CIE_ENABLE_VS

    rdcycle     t0
    rdinstret   t1

    .rept 256
    vsetivli    zero, 8, e8, mf2, ta, ma
    vle8.v      v8, (a0)
    vle8.v      v9, (a1)
    vwmul.vv    v10, v8, v9
    vsetivli    zero, 8, e16, m1, ta, ma
    vmv.v.i     v12, 0
    vwredsum.vs v14, v10, v12
    vsetivli    zero, 1, e32, m1, ta, ma
    vse32.v     v14, (a2)
    .endr

    rdinstret   t2
    rdcycle     t3

    sub         t3, t3, t0
    sub         t2, t2, t1

    sd          t3, 0(a3)
    sd          t2, 0(a4)

    ret

    .size cie_baseline_e2e_256, .-cie_baseline_e2e_256

/* Full-128b vdot16 compute-only path. Rotate v16..v23 to avoid WAW/RAW. */
    .balign 64
    .globl cie_vdot16_compute_256
    .type cie_vdot16_compute_256,@function
cie_vdot16_compute_256:
    CIE_ENABLE_VS
    vsetivli zero,16,e8,m1,ta,ma
    vle8.v v8,(a0)
    vle8.v v9,(a1)
    rdcycle t0
    rdinstret t1
    .rept 32
    .word 0x0a94080b
    .word 0x0a94088b
    .word 0x0a94090b
    .word 0x0a94098b
    .word 0x0a940a0b
    .word 0x0a940a8b
    .word 0x0a940b0b
    .word 0x0a940b8b
    .endr
    rdinstret t2
    rdcycle t3
    sub t3,t3,t0
    sub t2,t2,t1
    sd t3,0(a3)
    sd t2,0(a4)
    vsetivli zero,1,e32,m1,ta,ma
    vse32.v v16,(a2)
    ret
    .size cie_vdot16_compute_256,.-cie_vdot16_compute_256

/* Full-128b vdot16acc path with eight independently rotating accumulators. */
    .balign 64
    .globl cie_vdot16acc_compute_256
    .type cie_vdot16acc_compute_256,@function
cie_vdot16acc_compute_256:
    CIE_ENABLE_VS
    vsetivli zero,16,e8,m1,ta,ma
    vle8.v v8,(a0)
    vle8.v v9,(a1)
    .word 0x0a94080b
    .word 0x0a94088b
    .word 0x0a94090b
    .word 0x0a94098b
    .word 0x0a940a0b
    .word 0x0a940a8b
    .word 0x0a940b0b
    .word 0x0a940b8b
    rdcycle t0
    rdinstret t1
    .rept 32
    .word 0x0e94080b
    .word 0x0e94088b
    .word 0x0e94090b
    .word 0x0e94098b
    .word 0x0e940a0b
    .word 0x0e940a8b
    .word 0x0e940b0b
    .word 0x0e940b8b
    .endr
    rdinstret t2
    rdcycle t3
    sub t3,t3,t0
    sub t2,t2,t1
    sd t3,0(a3)
    sd t2,0(a4)
    vsetivli zero,1,e32,m1,ta,ma
    vse32.v v16,(a2)
    ret
    .size cie_vdot16acc_compute_256,.-cie_vdot16acc_compute_256

/* Standard RVV 16-term baseline, kept separate from the 8-term path. */
    .balign 64
    .globl cie_baseline16_compute_256
    .type cie_baseline16_compute_256,@function
cie_baseline16_compute_256:
    CIE_ENABLE_VS
    vsetivli zero,16,e8,m1,ta,ma
    vle8.v v8,(a0)
    vle8.v v9,(a1)
    rdcycle t0
    rdinstret t1
    .rept 256
    vwmul.vv v16,v8,v9
    vsetivli zero,16,e16,m2,ta,ma
    vmv.v.i v20,0
    vwredsum.vs v24,v16,v20
    vsetivli zero,16,e8,m1,ta,ma
    .endr
    rdinstret t2
    rdcycle t3
    sub t3,t3,t0
    sub t2,t2,t1
    sd t3,0(a3)
    sd t2,0(a4)
    vsetivli zero,1,e32,m1,ta,ma
    vse32.v v24,(a2)
    ret
    .size cie_baseline16_compute_256,.-cie_baseline16_compute_256
