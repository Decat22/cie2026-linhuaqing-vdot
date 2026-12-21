#include "../gemv/schedule.inc"

/* a0=W, a1=x, a2=y, a3=positive row count divisible by eight.
 * Caller enables VS. Keep the activation resident across all row blocks.
 */
    .globl cie_project64
    .type cie_project64,@function
cie_project64:
    PRELOAD64
.Lrows:
    ROWS4 24,0
    ROWS4 28,0
    OUTPUT8 0
    addi a3,a3,-8
    bnez a3,.Lrows
    ret
    .size cie_project64,.-cie_project64

/* Eight rows of 128 bytes. Each row pointer visits offsets
 * 0, 512, 64, 576, then 1024 for the next eight-row block.
 * The second half starts with VDOTACC to preserve the first partial sum.
 */
    .balign 16
    .globl cie_project128
    .type cie_project128,@function
cie_project128:
    vsetivli zero,16,e8,m1,ta,ma
    addi a5,a0,128
    addi a6,a0,256
    addi a7,a0,384
    addi a4,a1,64
.Lwide:
    vl4re8.v v0,(a1)
    HIGH_HALVES
    ROWS4 24,0,512
    ROWS4 28,0,-448
    vl4re8.v v0,(a4)
    HIGH_HALVES
    ROWS4 24,0,512,3
    ROWS4 28,0,448,3
    OUTPUT8 0
    addi a3,a3,-8
    bnez a3,.Lwide
    ret
    .size cie_project128,.-cie_project128
