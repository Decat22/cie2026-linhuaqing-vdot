#include "tile4.inc"

    .globl cie_gemv_tile4
    .type cie_gemv_tile4,@function
cie_gemv_tile4:
    li t6,1536
    csrs mstatus,t6
    rdcycle t0
    rdinstret t1
    vsetivli zero,16,e8,m1,ta,ma
    vl4re8.v v0,(a1)
    addi a6,a0,128
#if LOAD_ROWS != 2
    addi a5,a0,64
    addi a7,a0,192
#endif
    vslidedown.vi v7,v3,8
    vmv.v.v v6,v3
    vslidedown.vi v5,v2,8
    vmv.v.v v4,v2
    vslidedown.vi v3,v1,8
    vmv.v.v v2,v1
    vslidedown.vi v1,v0,8
    .rept 2
    TILE4 24
    TILE4 28
    vsetivli zero,1,e32,m1,ta,ma
#if SEG_STORE
    vsseg8e32.v v24,(a2)
    addi a2,a2,32
#else
    .irp reg,24,25,26,27,28,29,30,31
    vse32.v v\reg,(a2)
    addi a2,a2,4
    .endr
#endif
    vsetivli zero,16,e8,m1,ta,ma
    .endr
    rdcycle t5
    rdinstret t6
    sub t5,t5,t0
    sub t6,t6,t1
    sd t5,0(a3)
    sd t6,0(a4)
    ret
    .size cie_gemv_tile4,.-cie_gemv_tile4
