/* Combine adjacent high-half slides using LMUL > 1. Only bytes 0..7
 * of each physical vector are consumed by dot8. Bytes 8..15 may cross
 * register boundaries without affecting the result. */
#include "schedule.inc"
#ifndef GROUP_SIZE
#define GROUP_SIZE 4
#endif

.macro SLIDE_ROWS
#if GROUP_SIZE == 2
    vsetvli t2,zero,e8,m2,ta,ma
    .irp reg,8,10,12,14,16,18,20,22
#elif GROUP_SIZE == 4
    vsetvli t2,zero,e8,m4,ta,ma
    .irp reg,8,12,16,20
#elif GROUP_SIZE == 8
    vsetvli t2,zero,e8,m8,ta,ma
    .irp reg,8,16
#else
#error Unsupported register grouping
#endif
    vslidedown.vi v\reg,v\reg,8
    .endr
    vsetivli zero,16,e8,m1,ta,ma
.endm

.macro GROUP_ROWS acc,last
    vl4re8.v v8,(a0)
    vl4re8.v v12,(a5)
    vl4re8.v v16,(a6)
    vl4re8.v v20,(a7)
    .if !\last
    addi a0,a0,256
    addi a5,a5,256
    addi a6,a6,256
    addi a7,a7,256
    .endif
    QUAD 1,\acc,0,0
    QUAD 3,\acc,1,1
    QUAD 3,\acc,2,2
    QUAD 3,\acc,3,3
    SLIDE_ROWS
    QUAD 3,\acc,4,0
    QUAD 3,\acc,5,1
    QUAD 3,\acc,6,2
    QUAD 3,\acc,7,3
.endm

    .globl cie_gemv_grouped
    .type cie_gemv_grouped,@function
cie_gemv_grouped:
    li t6,1536
    csrs mstatus,t6
    rdcycle t0
    rdinstret t1
    PRELOAD64
    GROUP_ROWS 24,0
    GROUP_ROWS 28,0
    OUTPUT8 0
    GROUP_ROWS 24,0
    GROUP_ROWS 28,1
    OUTPUT8 1
    rdcycle t5
    rdinstret t6
    sub t5,t5,t0
    sub t6,t6,t1
    sd t5,0(a3)
    sd t6,0(a4)
    ret
    .size cie_gemv_grouped,.-cie_gemv_grouped
