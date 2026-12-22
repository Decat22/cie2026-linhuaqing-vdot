/* Row-major INT8 projections on VLEN=128. Expand each group of 64
 * signed bytes, then widen again before summing: two products of
 * (-128)*(-128) would overflow a signed halfword. */
    .text
    .balign 16
.macro PAIR x, seed0, seed1
    vsetvli t0,zero,e8,m4,ta,ma
    vl4re8.v v8,(a0)
    vwmul.vv v16,v8,\x
    vl4re8.v v8,(a5)
    vwmul.vv v24,v8,\x
    vsetvli zero,zero,e16,m8,ta,ma
    vwredsum.vs v12,v16,\seed0
    vwredsum.vs v13,v24,\seed1
.endm
.macro WIDE cols
    .globl cie_rvv\cols
    .type cie_rvv\cols,@function
cie_rvv\cols:
    vsetivli zero,1,e32,m1,ta,ma
    vmv.s.x v14,zero
    vl4re8.v v0,(a1)
    .if \cols == 128
    addi a1,a1,64
    vl4re8.v v4,(a1)
    .endif
    addi a5,a0,\cols
1:
    PAIR v0,v14,v14
    .if \cols == 128
    addi a0,a0,64
    addi a5,a5,64
    PAIR v4,v12,v13
    .endif
    addi a0,a0,\cols+64
    addi a5,a5,\cols+64
    vsetivli zero,1,e32,m1,ta,ma
    vse32.v v12,(a2)
    addi a2,a2,4
    vse32.v v13,(a2)
    addi a2,a2,4
    addi a3,a3,-2
    bnez a3,1b
    ret
    .size cie_rvv\cols,.-cie_rvv\cols
.endm
    WIDE 64
    WIDE 128
