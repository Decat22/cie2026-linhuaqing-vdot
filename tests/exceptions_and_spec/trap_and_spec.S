    .section .text
    .balign 4

/*
 * CIE2026 Finals — Cross-Exception, Register-Preservation & Speculative-Flush Harness
 *
 * op_kind encodings:
 *   0 = vdot.vv    v10, v9,  v8  (0x0294050b: odd vs2=v9 -> unaligned for m2/m4/m8)
 *   1 = vdotacc.vv v10, v9,  v8  (0x0694050b: odd vs2=v9 -> unaligned for m2/m4/m8)
 *   2 = vdot.vv    v9,  v10, v8  (0x02a4048b: odd vd=v9  -> unaligned for m2/m4/m8)
 *   3 = vdotacc.vv v9,  v10, v8  (0x06a4048b: odd vd=v9  -> unaligned for m2/m4/m8)
 *   4 = vdot.vv    v10, v9,  v8, v0.t (0x0094050b: masked vm=0 -> Decode illegal)
 *   5 = vdotacc.vv v10, v9,  v8, v0.t (0x0494050b: masked vm=0 -> Decode illegal)
 *   6 = vdot.vv    v16, v8,  v0  (0x0280080b: 8-aligned regs -> reaches VIMacU for m2/m4/m8!)
 *   7 = vdotacc.vv v16, v8,  v0  (0x0680080b: 8-aligned regs -> reaches VIMacU for m2/m4/m8!)
 */

.macro VDOT_VV vd, vs1, vs2
    .word   (1 << 25) | (\vs2 << 20) | (\vs1 << 15) | (0 << 12) | (\vd << 7) | 0x0b
.endm

.macro VDOTACC_VV vd, vs1, vs2
    .word   (3 << 25) | (\vs2 << 20) | (\vs1 << 15) | (0 << 12) | (\vd << 7) | 0x0b
.endm

    .globl cie_exec_expect_trap
    .type  cie_exec_expect_trap, @function
cie_exec_expect_trap:
    addi    sp, sp, -48
    sd      s0, 0(sp)
    sd      s1, 8(sp)
    sd      s2, 16(sp)
    sd      s3, 24(sp)
    sd      ra, 32(sp)

    mv      s1, a4
    sd      zero, 0(s1)
    sd      zero, 8(s1)
    sd      zero, 16(s1)
    sd      zero, 24(s1)
    sd      zero, 32(s1)

    li      t0, 0x600
    csrs    mstatus, t0

    csrr    s0, mtvec
    la      t0, .L_trap_entry
    csrw    mtvec, t0

    /* Preload sentinel into v10, v9, v16 and test data into v8, v0 */
    csrw    vstart, zero
    vsetivli t0, 4, e32, m1, ta, ma
    la      t1, .L_sentinel_data
    vle32.v v10, (t1)
    vle32.v v9,  (t1)
    vle32.v v16, (t1)
    addi    t2, t1, 16
    vle32.v v8,  (t2)
    vle32.v v0,  (t2)

    /* Configure target vtype = a0, vl = a1, vstart = a2 */
    vsetvl  t0, a1, a0
    csrw    vstart, a2

    li      t3, 0
    beq     a3, t3, .L_op0
    li      t3, 1
    beq     a3, t3, .L_op1
    li      t3, 2
    beq     a3, t3, .L_op2
    li      t3, 3
    beq     a3, t3, .L_op3
    li      t3, 4
    beq     a3, t3, .L_op4
    li      t3, 5
    beq     a3, t3, .L_op5
    li      t3, 6
    beq     a3, t3, .L_op6
    li      t3, 7
    beq     a3, t3, .L_op7
    li      t3, 8
    beq     a3, t3, .L_op8
    j       .L_op9

    .balign 4
.L_op0:
    la      t4, .L_pc0
    sd      t4, 32(s1)
.L_pc0:
    .word   0x0294050b
    j       .L_after_op

    .balign 4
.L_op1:
    la      t4, .L_pc1
    sd      t4, 32(s1)
.L_pc1:
    .word   0x0694050b
    j       .L_after_op

    .balign 4
.L_op2:
    la      t4, .L_pc2
    sd      t4, 32(s1)
.L_pc2:
    .word   0x02a4048b
    j       .L_after_op

    .balign 4
.L_op3:
    la      t4, .L_pc3
    sd      t4, 32(s1)
.L_pc3:
    .word   0x06a4048b
    j       .L_after_op

    .balign 4
.L_op4:
    la      t4, .L_pc4
    sd      t4, 32(s1)
.L_pc4:
    .word   0x0094050b
    j       .L_after_op

    .balign 4
.L_op5:
    la      t4, .L_pc5
    sd      t4, 32(s1)
.L_pc5:
    .word   0x0494050b
    j       .L_after_op

    .balign 4
.L_op6:
    la      t4, .L_pc6
    sd      t4, 32(s1)
.L_pc6:
    .word   0x0280080b          /* vdot.vv v16, v8, v0 (8-aligned) */
    j       .L_after_op

    .balign 4
.L_op7:
    la      t4, .L_pc7
    sd      t4, 32(s1)
.L_pc7:
    .word   0x0680080b          /* vdotacc.vv v16, v8, v0 (8-aligned) */
    j       .L_after_op

    .balign 4
.L_op8:
    la      t4, .L_pc8
    sd      t4, 32(s1)
.L_pc8:
    .word   0x0a94050b          /* vdot16.vv v10, v9, v8 */
    j       .L_after_op

    .balign 4
.L_op9:
    la      t4, .L_pc9
    sd      t4, 32(s1)
.L_pc9:
    .word   0x0e94050b          /* vdot16acc.vv v10, v9, v8 */
    j       .L_after_op

    .balign 4
.L_trap_entry:
    li      t0, 1
    sd      t0, 0(s1)
    csrr    t0, mcause
    sd      t0, 8(s1)
    csrr    t0, mepc
    sd      t0, 16(s1)
    csrr    t0, mtval
    sd      t0, 24(s1)
    la      t0, .L_after_op
    csrw    mepc, t0
    mret

    .balign 4
.L_after_op:
    csrw    vstart, zero
    vsetivli t0, 4, e32, m1, ta, ma
    addi    t1, s1, 40
    vse32.v v10, (t1)
    addi    t1, s1, 56
    vse32.v v9,  (t1)
    addi    t1, s1, 72
    vse32.v v16, (t1)

    csrw    mtvec, s0
    ld      s0, 0(sp)
    ld      s1, 8(sp)
    ld      s2, 16(sp)
    ld      s3, 24(sp)
    ld      ra, 32(sp)
    addi    sp, sp, 48
    ret
    .size cie_exec_expect_trap, .-cie_exec_expect_trap


/* ============================================================
 * Out-of-Order Branch-Misprediction Speculative Cancellation Stress
 * ============================================================ */
    .globl cie_speculative_branch_stress
    .type  cie_speculative_branch_stress, @function
cie_speculative_branch_stress:
    addi    sp, sp, -32
    sd      s0, 0(sp)
    sd      s1, 8(sp)
    sd      ra, 16(sp)

    li      t0, 0x600
    csrs    mstatus, t0

    li      s1, 0
    csrr    s0, mtvec
    la      t0, .L_spec_unexpected_trap
    csrw    mtvec, t0

    csrw    vstart, zero
    vsetivli zero, 16, e8, m1, ta, ma
    vle8.v  v8, (a0)
    vle8.v  v9, (a1)

    VDOT_VV 10, 8, 9
    vsetivli zero, 4, e32, m1, ta, ma
    la      t1, .L_wrap_init
    vle32.v v11, (t1)
    vsetivli zero, 16, e8, m1, ta, ma

    li      t2, 64
    li      t5, 7919

.L_spec_loop:
    addi    t6, t2, -1
    mul     t3, t6, t5
    divu    t4, t3, t5
    beqz    t4, .L_spec_escape

    VDOTACC_VV 10, 8, 9
    VDOTACC_VV 11, 8, 9

    bnez    t4, .L_spec_next
    .word   0x0094050b
    .word   0x0494050b

.L_spec_next:
    addi    t2, t2, -1
    bnez    t2, .L_spec_loop

.L_spec_escape:
    vsetivli zero, 4, e32, m1, ta, ma
    vse32.v v10, (a2)
    addi    t1, a2, 16
    vse32.v v11, (t1)
    sw      s1, 32(a2)

    csrw    mtvec, s0
    ld      s0, 0(sp)
    ld      s1, 8(sp)
    ld      ra, 16(sp)
    addi    sp, sp, 32
    ret

    .balign 4
.L_spec_unexpected_trap:
    li      s1, 1
    csrr    t0, mepc
    addi    t0, t0, 4
    csrw    mepc, t0
    mret
    .size cie_speculative_branch_stress, .-cie_speculative_branch_stress

    .section .rodata
    .balign 16
.L_sentinel_data:
    .word   0x11223344, 0x55667788, 0x99aabbcc, 0xddeeff00
    .word   0x01020304, 0x05060708, 0x090a0b0c, 0x0d0e0f10
.L_wrap_init:
    .word   0xfffffff0, 0xdeadbeef, 0xcafebabe, 0x12345678
