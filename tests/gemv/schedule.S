#include "schedule.inc"

    .globl cie_gemv_schedule
    .type cie_gemv_schedule,@function
cie_gemv_schedule:
    li t6,1536
    csrs mstatus,t6
    rdcycle t0
    rdinstret t1
    PRELOAD64
    ROWS4 24,0
    ROWS4 28,0
    OUTPUT8 0
    ROWS4 24,0
    ROWS4 28,1
    OUTPUT8 1
    rdcycle t5
    rdinstret t6
    sub t5,t5,t0
    sub t6,t6,t1
    sd t5,0(a3)
    sd t6,0(a4)
    ret
    .size cie_gemv_schedule,.-cie_gemv_schedule
