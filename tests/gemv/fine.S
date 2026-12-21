/* Reorder independent low dots and slides without changing the high dots.
 * This kernel is specific to the 16x64 case with contiguous rows.
 */
#include "schedule.inc"
#ifndef BATCH
#define BATCH 4
#endif
#ifndef PAIRED
#define PAIRED 0
#endif
#ifndef EARLY
#define EARLY 0
#endif

.macro LOW op,acc,col,row
    .word (\op << 25) | ((8+4*\row+\col) << 20) | (\col << 15) | ((\acc+\row) << 7) | 0x0b
.endm
.macro GROUP op,acc,col,a,b,c,d
    LOW \op,\acc,\col,0
#if BATCH == 1
    vslidedown.vi v\a,v\a,8
#endif
    LOW \op,\acc,\col,1
#if BATCH == 2
    vslidedown.vi v\a,v\a,8
#endif
#if BATCH <= 2
    vslidedown.vi v\b,v\b,8
#endif
    LOW \op,\acc,\col,2
#if BATCH == 1
    vslidedown.vi v\c,v\c,8
#endif
    LOW \op,\acc,\col,3
#if BATCH == 4
    SHIFT4 \a,\b,\c,\d
#else
#if BATCH == 2
    vslidedown.vi v\c,v\c,8
#endif
    vslidedown.vi v\d,v\d,8
#endif
.endm
.macro BLOCK4 acc,first,last
#if PAIRED
    vl8re8.v v8,(a0)
    vl8re8.v v16,(a6)
#else
    vl4re8.v v8,(a0)
    vl4re8.v v12,(a5)
    vl4re8.v v16,(a6)
    vl4re8.v v20,(a7)
#endif
    .if \first && EARLY
    HIGH_HALVES
    .endif
    .if !\last
    addi a0,a0,256
#if !PAIRED
    addi a5,a5,256
#endif
    addi a6,a6,256
#if !PAIRED
    addi a7,a7,256
#endif
    .endif
    GROUP 1,\acc,0,8,12,16,20
    GROUP 3,\acc,1,9,13,17,21
    GROUP 3,\acc,2,10,14,18,22
    GROUP 3,\acc,3,11,15,19,23
    QUAD 3,\acc,4,0
    QUAD 3,\acc,5,1
    QUAD 3,\acc,6,2
    QUAD 3,\acc,7,3
.endm

    .globl cie_gemv_fine
    .type cie_gemv_fine,@function
cie_gemv_fine:
    li t6,1536
    csrs mstatus,t6
    rdcycle t0
    rdinstret t1
    vsetivli zero,16,e8,m1,ta,ma
    vl4re8.v v0,(a1)
#if !PAIRED
    addi a5,a0,64
#endif
    addi a6,a0,128
#if !PAIRED
    addi a7,a0,192
#endif
#if !EARLY
    HIGH_HALVES
#endif
    BLOCK4 24,1,0
    BLOCK4 28,0,0
    OUTPUT8 0
    BLOCK4 24,0,0
    BLOCK4 28,0,1
    OUTPUT8 1
    rdcycle t5
    rdinstret t6
    sub t5,t5,t0
    sub t6,t6,t1
    sd t5,0(a3)
    sd t6,0(a4)
    ret
    .size cie_gemv_fine,.-cie_gemv_fine
