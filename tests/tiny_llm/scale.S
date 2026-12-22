/* Exact signed division by a row invariant, followed by INT8 clipping.
 * VLEN=128. v24..31 hold 16 signed 64-bit products. */
    .text
    .balign 16
    .globl cie_scale64
    .type cie_scale64,@function
cie_scale64:
    li t0,-128
    li t1,127
    li t2,4
.Lscale:
    vsetivli zero,16,e16,m2,ta,ma
    vle16.v v8,(a0)
    vle8.v v10,(a1)
    addi a0,a0,32
    addi a1,a1,16
    vsext.vf2 v12,v10
    vwmul.vv v16,v8,v12
    vsetivli zero,16,e32,m4,ta,ma
    vwmul.vx v24,v16,a3
    vsrl.vi v20,v16,31
    vnsra.wx v16,v24,a4
    vadd.vv v16,v16,v20
    vmax.vx v16,v16,t0
    vmin.vx v16,v16,t1
    vsetivli zero,16,e16,m2,ta,ma
    vnsra.wi v12,v16,0
    vsetivli zero,16,e8,m1,ta,ma
    vnsra.wi v10,v12,0
    vse8.v v10,(a2)
    addi a2,a2,16
    addi t2,t2,-1
    bnez t2,.Lscale
    ret
    .size cie_scale64,.-cie_scale64
