/* Eight row pointers, eight independent dot chains, no reformatting.
 * t0,t1 hold counters. a3,a4 hold result pointers for the counters.
 * v0..7 hold x, v8..15 hold weights, v16..31 hold y.
 */
    .text
    .balign 16
.macro LOAD_COL ptr, weight
    vle8.v v\weight,(\ptr)
    addi \ptr,\ptr,16
.endm
.macro COL8 op, acc, col
    LOAD_COL a0,8
    LOAD_COL t2,9
    LOAD_COL t3,10
    LOAD_COL t4,11
    LOAD_COL t5,12
    LOAD_COL a5,13
    LOAD_COL a6,14
    LOAD_COL a7,15
    .irp r,0,1,2,3,4,5,6,7
    .word (\op << 25) | ((8+\r) << 20) | (\col << 15) | ((\acc+\r) << 7) | 0x0b
    .endr
    .irp reg,8,9,10,11,12,13,14,15
    vslidedown.vi v\reg,v\reg,8
    .endr
    .irp r,0,1,2,3,4,5,6,7
    .word (3 << 25) | ((8+\r) << 20) | ((\col+1) << 15) | ((\acc+\r) << 7) | 0x0b
    .endr
.endm
.macro TILE8 acc
    addi t2,a0,64
    addi t3,a0,128
    addi t4,a0,192
    addi t5,a0,256
    addi a5,a0,320
    addi a6,a0,384
    addi a7,a0,448
    COL8 1,\acc,0
    COL8 3,\acc,2
    COL8 3,\acc,4
    COL8 3,\acc,6
.endm
    .globl cie_gemv_tile8
    .type cie_gemv_tile8,@function
cie_gemv_tile8:
    li t6,1536
    csrs mstatus,t6
    rdcycle t0
    rdinstret t1
    vsetivli zero,16,e8,m1,ta,ma
    .irp reg,0,2,4,6
    vle8.v v\reg,(a1)
    addi a1,a1,16
    .endr
    vslidedown.vi v1,v0,8
    vslidedown.vi v3,v2,8
    vslidedown.vi v5,v4,8
    vslidedown.vi v7,v6,8
    TILE8 16
    mv a0,a7
    TILE8 24
    vsetivli zero,1,e32,m1,ta,ma
    .irp reg,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31
    vse32.v v\reg,(a2)
    addi a2,a2,4
    .endr
    rdcycle t5
    rdinstret t6
    sub t5,t5,t0
    sub t6,t6,t1
    sd t5,0(a3)
    sd t6,0(a4)
    ret
    .size cie_gemv_tile8,.-cie_gemv_tile8
