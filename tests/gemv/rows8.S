/* Two 32-byte panels per row, eight independent sums. VLEN=128.
 * v0..7 activations, v8..23 weights in pairs, v24..31 results.
 */
#include "schedule.inc"

.macro PANEL_LOAD ptr,reg,step
    vl2re8.v v\reg,(\ptr)
    .if \step
    addi \ptr,\ptr,\step
    .endif
.endm

.macro DOT8_ROWS op,x,w
    .irp r,0,1,2,3,4,5,6,7
    .word (\op << 25) | ((\w+2*\r) << 20) | ((\x) << 15) | ((24+\r) << 7) | 0x0b
    .endr
.endm

.macro EVEN_SLIDES
    SHIFT4 8,10,12,14
    SHIFT4 16,18,20,22
.endm
.macro ODD_SLIDES
    SHIFT4 9,11,13,15
    SHIFT4 17,19,21,23
.endm

.macro PANEL8 op,x,step
    PANEL_LOAD a0,8,\step
    PANEL_LOAD t2,10,\step
    PANEL_LOAD t3,12,\step
    PANEL_LOAD t4,14,\step
    PANEL_LOAD t5,16,\step
    PANEL_LOAD a5,18,\step
    PANEL_LOAD a6,20,\step
    PANEL_LOAD a7,22,\step
    DOT8_ROWS \op,\x,8
#if PANEL_ORDER == 0
    DOT8_ROWS 3,\x+1,9
    EVEN_SLIDES
    ODD_SLIDES
    DOT8_ROWS 3,\x+4,8
#elif PANEL_ORDER == 1
    EVEN_SLIDES
    DOT8_ROWS 3,\x+1,9
    ODD_SLIDES
    DOT8_ROWS 3,\x+4,8
#elif PANEL_ORDER == 2
    EVEN_SLIDES
    DOT8_ROWS 3,\x+4,8
    DOT8_ROWS 3,\x+1,9
    ODD_SLIDES
#elif PANEL_ORDER == 3
    EVEN_SLIDES
    DOT8_ROWS 3,\x+1,9
    DOT8_ROWS 3,\x+4,8
    ODD_SLIDES
#else
#error Unsupported panel order
#endif
    DOT8_ROWS 3,\x+5,9
.endm

    .globl cie_gemv_rows8
    .type cie_gemv_rows8,@function
cie_gemv_rows8:
    li t6,1536
    csrs mstatus,t6
    rdcycle t0
    rdinstret t1
    vsetivli zero,16,e8,m1,ta,ma
    vl4re8.v v0,(a1)
    addi t2,a0,64
    addi t3,a0,128
    addi t4,a0,192
    addi t5,a0,256
    addi a5,a0,320
    addi a6,a0,384
    addi a7,a0,448
    HIGH_HALVES
    PANEL8 1,0,32
    PANEL8 3,2,480
    OUTPUT8 0
    PANEL8 1,0,32
    PANEL8 3,2,0
    OUTPUT8 1
    rdcycle t5
    rdinstret t6
    sub t5,t5,t0
    sub t6,t6,t1
    sd t5,0(a3)
    sd t6,0(a4)
    ret
    .size cie_gemv_rows8,.-cie_gemv_rows8
