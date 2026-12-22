/* Iterate over time, keeping all channels of the head in v16..19.
 * 8 * 1024 * 128 fits int32. Division is exact for 1024 <= sum <= 8192. */
    .text
    .balign 16
    .globl cie_mix16
    .type cie_mix16,@function
cie_mix16:
    vsetivli zero,16,e32,m4,ta,ma
    vmv.v.i v16,0
    vsetivli zero,16,e16,m2,ta,ma
.Lvalue:
    vle8.v v8,(a0)
    lw t0,0(a1)
    addi a0,a0,64
    addi a1,a1,4
    vsext.vf2 v12,v8
    addi a2,a2,-1
    vwmacc.vx v16,t0,v12
    bnez a2,.Lvalue
    li t0,38
    vsetivli zero,16,e32,m4,ta,ma
    vwmul.vx v24,v16,a4
    vsrl.vi v20,v16,31
    vnsra.wx v16,v24,t0
    vadd.vv v16,v16,v20
    vsetivli zero,16,e16,m2,ta,ma
    vnsra.wi v12,v16,0
    vsetivli zero,16,e8,m1,ta,ma
    vnsra.wi v8,v12,0
    vse8.v v8,(a3)
    ret
    .size cie_mix16,.-cie_mix16
