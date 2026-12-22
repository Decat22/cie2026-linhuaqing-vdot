#include "../gemv/schedule.inc"

/* Pair two eight-row blocks. Reverse the half order in the second
 * block to reuse the upper activation without extra registers.
 * At loop entry the lower activation is already in v0..7. */
    .globl cie_reuse128
    .type cie_reuse128,@function
cie_reuse128:
    vsetivli zero,16,e8,m1,ta,ma
    addi a5,a0,128
    addi a6,a0,256
    addi a7,a0,384
    addi a4,a1,64
    vl4re8.v v0,(a1)
    HIGH_HALVES
.Lpair:
    ROWS4 24,0,512
    ROWS4 28,0,-448
    vl4re8.v v0,(a4)
    HIGH_HALVES
    ROWS4 24,0,512,3
    ROWS4 28,0,512,3
    OUTPUT8 0
    ROWS4 24,0,512
    ROWS4 28,0,-576
    vl4re8.v v0,(a1)
    HIGH_HALVES
    ROWS4 24,0,512,3
    ROWS4 28,0,512,3
    OUTPUT8 0
    addi a3,a3,-16
    bnez a3,.Lpair
    ret
    .size cie_reuse128,.-cie_reuse128
