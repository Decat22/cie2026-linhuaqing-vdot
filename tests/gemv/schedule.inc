/* VLEN=128. Map the four loaded activation chunks directly to v0..3.
 * v4..7 hold the high halves, without copying the original chunks.
 */
#ifndef SLIDE_PHASE
#define SLIDE_PHASE 1
#endif
/* Number of low-half groups issued before consuming the first high half. */
#ifndef HIGH_LAG
#define HIGH_LAG 4
#endif
#if HIGH_LAG < 1 || HIGH_LAG > 4 || (HIGH_LAG != 4 && SLIDE_PHASE != 1)
#error Invalid slide schedule
#endif
#ifndef STORE_MODE
#define STORE_MODE 0
#endif
    .text
    .balign 16
.macro QUAD op, acc, col, offset
    .irp r,0,1,2,3
    .word (\op << 25) | ((8+4*\r+\offset) << 20) | ((\col) << 15) | ((\acc+\r) << 7) | 0x0b
    .endr
.endm
.macro SHIFT4 a,b,c,d
    .irp reg,\a,\b,\c,\d
    vslidedown.vi v\reg,v\reg,8
    .endr
.endm
.macro ROWS4 acc,last,step=256,first=1
    vl4re8.v v8,(a0)
    vl4re8.v v12,(a5)
    vl4re8.v v16,(a6)
    vl4re8.v v20,(a7)
    .if !\last
    addi a0,a0,\step
    addi a5,a5,\step
    addi a6,a6,\step
    addi a7,a7,\step
    .endif
    QUAD \first,\acc,0,0
#if SLIDE_PHASE == 1
    SHIFT4 8,12,16,20
#endif
#if HIGH_LAG <= 1
    QUAD 3,\acc,5-HIGH_LAG,1-HIGH_LAG
#endif
    QUAD 3,\acc,1,1
#if SLIDE_PHASE == 1
    SHIFT4 9,13,17,21
#elif SLIDE_PHASE == 2
    SHIFT4 8,12,16,20
    SHIFT4 9,13,17,21
#endif
#if HIGH_LAG <= 2
    QUAD 3,\acc,6-HIGH_LAG,2-HIGH_LAG
#endif
    QUAD 3,\acc,2,2
#if SLIDE_PHASE == 1
    SHIFT4 10,14,18,22
#endif
#if HIGH_LAG <= 3
    QUAD 3,\acc,7-HIGH_LAG,3-HIGH_LAG
#endif
    QUAD 3,\acc,3,3
#if SLIDE_PHASE == 0
    SHIFT4 8,12,16,20
    SHIFT4 9,13,17,21
#endif
#if SLIDE_PHASE != 1
    SHIFT4 10,14,18,22
#endif
    SHIFT4 11,15,19,23
#if HIGH_LAG >= 4
    QUAD 3,\acc,4,0
#endif
#if HIGH_LAG >= 3
    QUAD 3,\acc,5,1
#endif
#if HIGH_LAG >= 2
    QUAD 3,\acc,6,2
#endif
    QUAD 3,\acc,7,3
.endm
.macro OUTPUT8 last
#if STORE_MODE == 2
    vsetivli zero,4,e8,m1,ta,ma
#else
    vsetivli zero,1,e32,m1,ta,ma
#endif
    .irp reg,24,25,26,27,28,29,30,31
#if STORE_MODE == 1
    vmv.x.s t2,v\reg
    sw t2,4*(\reg-24)(a2)
#else
#if STORE_MODE == 2
    vse8.v v\reg,(a2)
#else
    vse32.v v\reg,(a2)
#endif
    .if (\reg != 31) || !\last
    addi a2,a2,4
    .endif
#endif
    .endr
    .if !\last
#if STORE_MODE == 1
    addi a2,a2,32
#endif
    vsetivli zero,16,e8,m1,ta,ma
    .endif
.endm
.macro HIGH_HALVES
    vslidedown.vi v4,v0,8
    vslidedown.vi v5,v1,8
    vslidedown.vi v6,v2,8
    vslidedown.vi v7,v3,8
.endm
.macro PRELOAD64
    vsetivli zero,16,e8,m1,ta,ma
    vl4re8.v v0,(a1)
    addi a5,a0,64
    addi a6,a0,128
    addi a7,a0,192
    HIGH_HALVES
.endm
