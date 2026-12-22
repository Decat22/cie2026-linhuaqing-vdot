#include "../gemv/schedule.inc"

/* VLEN=128, eight rows per panel, positive row count divisible by 8.
 * Each vl8re8 brings in one 16-byte register per row. v24..31
 * accumulate independently. Alternate v8 and v16 for consecutive loads. */
.macro PANEL_DOT op,bank,x
    .irp row,0,1,2,3,4,5,6,7
    .word (\op << 25) | ((\bank+\row) << 20) | (\x << 15) | ((24+\row) << 7) | 0x0b
    .endr
.endm

.macro LOAD_BANKS
    vl8re8.v v8,(a0)
    addi a0,a0,128
    vl8re8.v v16,(a0)
    addi a0,a0,128
.endm

.macro COMPACT op,x,y,hx,hy
    LOAD_BANKS
    PANEL_DOT \op,8,\x
    SHIFT4 8,9,10,11
    SHIFT4 12,13,14,15
    PANEL_DOT 3,16,\y
    SHIFT4 16,17,18,19
    SHIFT4 20,21,22,23
    PANEL_DOT 3,8,\hx
    PANEL_DOT 3,16,\hy
.endm

.macro PADDED op,x,hx
    LOAD_BANKS
    PANEL_DOT \op,8,\x
    PANEL_DOT 3,16,\hx
.endm

.macro PROJECT name,padded
    .balign 16
    .globl \name
    .type \name,@function
\name:
    vsetivli zero,16,e8,m1,ta,ma
    vl4re8.v v0,(a1)
    HIGH_HALVES
1:
    .if \padded
    PADDED 1,0,4
    PADDED 3,1,5
    PADDED 3,2,6
    PADDED 3,3,7
    .else
    COMPACT 1,0,1,4,5
    COMPACT 3,2,3,6,7
    .endif
    OUTPUT8 0
    addi a3,a3,-8
    bnez a3,1b
    ret
    .size \name,.-\name
.endm

PROJECT cie_panel64,0
PROJECT cie_padded64,1
