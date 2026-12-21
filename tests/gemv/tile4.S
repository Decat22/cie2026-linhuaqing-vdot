/* Fixed VLEN=128, row-major W[16][64], x[64], y[16]. No packing.
 * v0..7: x in dot8 order. v8..23: four rows. v24..31: eight sums.
 * Each low dot consumes its source before the in-place high-half slide.
 */
#ifndef LOAD_ROWS
#define LOAD_ROWS 1
#endif
#ifndef SEG_STORE
#define SEG_STORE 0
#endif
    .text
    .balign 16
.macro DOT4 op, acc, col, offset
    .irp r,0,1,2,3
    .word (\op << 25) | ((8+4*\r+\offset) << 20) | (\col << 15) | ((\acc+\r) << 7) | 0x0b
    .endr
.endm

.macro TILE4 acc
#if LOAD_ROWS == 2
    vl8re8.v v8, (a0)
    vl8re8.v v16, (a6)
#elif LOAD_ROWS == 1
    vl4re8.v v8, (a0)
    vl4re8.v v12, (a5)
    vl4re8.v v16, (a6)
    vl4re8.v v20, (a7)
#else
    .irp base,8,9,10,11
    vle8.v v\base,(a0)
    addi a0,a0,16
    .endr
    .irp base,12,13,14,15
    vle8.v v\base,(a5)
    addi a5,a5,16
    .endr
    .irp base,16,17,18,19
    vle8.v v\base,(a6)
    addi a6,a6,16
    .endr
    .irp base,20,21,22,23
    vle8.v v\base,(a7)
    addi a7,a7,16
    .endr

#endif
#if LOAD_ROWS == 0
    addi a0,a0,192
    addi a5,a5,192
    addi a6,a6,192
    addi a7,a7,192
#else
    addi a0,a0,256
    addi a6,a6,256
#if LOAD_ROWS == 1
    addi a5,a5,256
    addi a7,a7,256
#endif
#endif
    DOT4 1,\acc,0,0
    DOT4 3,\acc,2,1
    DOT4 3,\acc,4,2
    DOT4 3,\acc,6,3
    .irp reg,8,12,16,20,9,13,17,21,10,14,18,22,11,15,19,23
    vslidedown.vi v\reg,v\reg,8
    .endr
    DOT4 3,\acc,1,0
    DOT4 3,\acc,3,1
    DOT4 3,\acc,5,2
    DOT4 3,\acc,7,3
.endm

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
