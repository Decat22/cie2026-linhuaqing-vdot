#include "../gemv/tile4.inc"

/* a0=W, a1=x, a2=y, a3=positive row count divisible by eight.
 * Caller enables VS. Keep the activation resident across all row blocks.
 */
    .globl cie_project64
    .type cie_project64,@function
cie_project64:
    vsetivli zero,16,e8,m1,ta,ma
    vl4re8.v v0,(a1)
    addi a5,a0,64
    addi a6,a0,128
    addi a7,a0,192
    vslidedown.vi v7,v3,8
    vmv.v.v v6,v3
    vslidedown.vi v5,v2,8
    vmv.v.v v4,v2
    vslidedown.vi v3,v1,8
    vmv.v.v v2,v1
    vslidedown.vi v1,v0,8
.Lrows:
    TILE4 24
    TILE4 28
    vsetivli zero,1,e32,m1,ta,ma
    .irp reg,24,25,26,27,28,29,30,31
    vse32.v v\reg,(a2)
    addi a2,a2,4
    .endr
    addi a3,a3,-8
    vsetivli zero,16,e8,m1,ta,ma
    bnez a3,.Lrows
    ret
    .size cie_project64,.-cie_project64
