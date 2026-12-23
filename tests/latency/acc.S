/* Measure the old_vd recurrence at two chain lengths. All inputs, including
 * the initial scalar accumulator, are prepared before the first counter read. */
    .text
.macro CHAIN n
    .balign 64
    .globl cie_acc_\n
    .type cie_acc_\n,@function
cie_acc_\n:
    li t6,1536
    csrs mstatus,t6
    vsetivli zero,8,e8,m1,ta,ma
    vle8.v v8,(a0)
    vle8.v v9,(a1)
    vmv.v.i v10,0
    rdcycle t0
    .rept \n
    .word 0x0694050b
    .endr
    rdcycle t1
    sub a0,t1,t0
    vsetivli zero,1,e32,m1,ta,ma
    vse32.v v10,(a2)
    ret
    .size cie_acc_\n,.-cie_acc_\n
.endm
    CHAIN 32
    CHAIN 64

/* The same recurrence with the full 16-term dot16acc instruction. */
.macro CHAIN16 n
    .balign 64
    .globl cie_acc16_\n
    .type cie_acc16_\n,@function
cie_acc16_\n:
    li t6,1536
    csrs mstatus,t6
    vsetivli zero,16,e8,m1,ta,ma
    vle8.v v8,(a0)
    vle8.v v9,(a1)
    vmv.v.i v10,0
    rdcycle t0
    .rept \n
    .word 0x0e94050b
    .endr
    rdcycle t1
    sub a0,t1,t0
    vsetivli zero,1,e32,m1,ta,ma
    vse32.v v10,(a2)
    ret
    .size cie_acc16_\n,.-cie_acc16_\n
.endm
    CHAIN16 32
    CHAIN16 64
