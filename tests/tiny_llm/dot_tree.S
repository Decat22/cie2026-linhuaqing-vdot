#include "../gemv/schedule.inc"

/* Only vdot.vv is used. Keep low partials in v16..23 and replace
 * the shifted weights with high partials in v8..15. */
.macro TREE_PAIR base
    vl4re8.v v8,(a0)
    vl4re8.v v12,(a5)
    .irp c,0,1,2,3
    .word (1<<25) | ((8+\c)<<20) | ((\base+\c)<<15) | ((16+\c)<<7) | 0x0b
    .word (1<<25) | ((12+\c)<<20) | ((\base+\c)<<15) | ((20+\c)<<7) | 0x0b
    .endr
    SHIFT4 8,9,10,11
    SHIFT4 12,13,14,15
    .irp c,0,1,2,3
    .word (1<<25) | ((8+\c)<<20) | ((\base+4+\c)<<15) | ((8+\c)<<7) | 0x0b
    .word (1<<25) | ((12+\c)<<20) | ((\base+4+\c)<<15) | ((12+\c)<<7) | 0x0b
    .endr
    vsetivli zero,1,e32,m1,ta,ma
    .irp c,0,1,2,3,4,5,6,7
    ADD_HALVES %(8+\c), %(16+\c)
    .endr
    vadd.vv v8,v8,v9
    vadd.vv v12,v12,v13
    vadd.vv v10,v10,v11
    vadd.vv v14,v14,v15
    vadd.vv v8,v8,v10
    vadd.vv v12,v12,v14
.endm

.altmacro
.macro ADD_HALVES lo, hi
    vadd.vv v\lo,v\lo,v\hi
.endm

.macro DOT_TREE cols
    .globl cie_tree\cols
    .type cie_tree\cols,@function
cie_tree\cols:
    addi a5,a0,\cols
    vsetivli zero,16,e8,m1,ta,ma
    vl4re8.v v0,(a1)
    HIGH_HALVES
    .if \cols == 128
    addi a1,a1,64
    vl4re8.v v24,(a1)
    vslidedown.vi v28,v24,8
    vslidedown.vi v29,v25,8
    vslidedown.vi v30,v26,8
    vslidedown.vi v31,v27,8
    .endif
1:
    TREE_PAIR 0
    .if \cols == 128
    vmv.x.s t0,v8
    vmv.x.s t1,v12
    addi a0,a0,64
    addi a5,a5,64
    vsetivli zero,16,e8,m1,ta,ma
    TREE_PAIR 24
    vadd.vx v8,v8,t0
    vadd.vx v12,v12,t1
    .endif
    addi a0,a0,\cols+64
    addi a5,a5,\cols+64
    vse32.v v8,(a2)
    addi a2,a2,4
    vse32.v v12,(a2)
    addi a2,a2,4
    vsetivli zero,16,e8,m1,ta,ma
    addi a3,a3,-2
    bnez a3,1b
    ret
    .size cie_tree\cols,.-cie_tree\cols
.endm
    DOT_TREE 64
    DOT_TREE 128
