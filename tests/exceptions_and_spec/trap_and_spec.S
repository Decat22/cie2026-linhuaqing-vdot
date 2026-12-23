    .section .text
    .balign 4

/*
 * CIE2026 Finals — Cross-Exception, Register-Preservation & Speculative-Flush Harness
 *
 * The op_kind index selects a fixed eight-byte slot in .L_ops. Source
 * operands in these macros are ordered as vd, vs1, vs2 (encoding order).
 */

.macro VDOT_VV vd, vs1, vs2
    .word   (1 << 25) | (\vs2 << 20) | (\vs1 << 15) | (0 << 12) | (\vd << 7) | 0x0b
.endm

.macro VDOTACC_VV vd, vs1, vs2
    .word   (3 << 25) | (\vs2 << 20) | (\vs1 << 15) | (0 << 12) | (\vd << 7) | 0x0b
.endm

.macro VDOT16_VV vd, vs1, vs2
    .word (5 << 25) | (\vs2 << 20) | (\vs1 << 15) | (\vd << 7) | 0x0b
.endm

.macro VDOT16ACC_VV vd, vs1, vs2
    .word (7 << 25) | (\vs2 << 20) | (\vs1 << 15) | (\vd << 7) | 0x0b
.endm

    .globl cie_exec_expect_trap_vs_off
    .type cie_exec_expect_trap_vs_off, @function
cie_exec_expect_trap_vs_off:
    li      a5, 1
    j       .L_setup
    .size cie_exec_expect_trap_vs_off, .-cie_exec_expect_trap_vs_off

    .globl cie_exec_expect_trap
    .type  cie_exec_expect_trap, @function
cie_exec_expect_trap:
    li      a5, 0
.L_setup:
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

    csrr    s2, mstatus
    andi    s2, s2, 0x600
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

    la      t4, .L_ops
    slli    t3, a3, 3
    add     t4, t4, t3
    sd      t4, 32(s1)
    beqz    a5, 1f
    li      t0, 0x600
    csrc    mstatus, t0
    csrr    t1, mstatus
    andi    t1, t1, 0x600
    bnez    t1, .L_after_op
1:  jr      t4

    .option push
    .option norvc
    .balign 4
.L_ops:
    .irp insn, 0x0294050b, 0x0694050b, 0x02a4048b, 0x06a4048b, 0x0094050b, 0x0494050b, 0x0280080b, 0x0680080b, 0x0a94050b, 0x0e94050b, 0x0894050b, 0x0c94050b, 0x0a80080b, 0x0e80080b, 0x0aa4048b, 0x0ea4048b
    .word   \insn
    j       .L_after_op
    .endr
    .option pop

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
    /* No vector CSR or instruction can run until VS is enabled again. */
    li      t0, 0x600
    csrs    mstatus, t0
    csrw    vstart, zero
    vsetivli t0, 4, e32, m1, ta, ma
    addi    t1, s1, 40
    vse32.v v10, (t1)
    addi    t1, s1, 56
    vse32.v v9,  (t1)
    addi    t1, s1, 72
    vse32.v v16, (t1)

    csrw    mtvec, s0
    li      t0, 0x600
    csrc    mstatus, t0
    csrs    mstatus, s2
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
    VDOT16_VV 12, 8, 9
    vsetivli zero, 4, e32, m1, ta, ma
    la      t1, .L_wrap_init
    vle32.v v11, (t1)
    vle32.v v13, (t1)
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
    VDOT16ACC_VV 12, 8, 9
    VDOT16ACC_VV 13, 8, 9

    bnez    t4, .L_spec_next
    VDOT16_VV 12, 8, 9
    VDOT16ACC_VV 13, 8, 9
    .word   0x0894050b
    .word   0x0c94050b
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
    addi    t1, a2, 32
    vse32.v v12, (t1)
    addi    t1, a2, 48
    vse32.v v13, (t1)
    sw      s1, 64(a2)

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
