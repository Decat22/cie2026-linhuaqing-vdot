/* Iterate over time, keeping all channels of the head in v16..19.
 * 8 * 1024 * 128 fits int32. Division is exact for 1024 <= sum <= 8192. */
    .text
    .balign 64
    .globl cie_mix16
    .type cie_mix16,@function
cie_mix16:
    beqz a2,.Lmix16_done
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
    vsetivli zero,16,e32,m4,ta,ma
    vsrl.vi v20,v16,31
    vmulh.vx v24,v16,a4
    vsra.vi v24,v24,6
    vadd.vv v16,v24,v20
    vsetivli zero,16,e16,m2,ta,ma
    vnsra.wi v12,v16,0
    vsetivli zero,16,e8,m1,ta,ma
    vnsra.wi v8,v12,0
    vse8.v v8,(a3)
.Lmix16_done:
    ret
    .size cie_mix16,.-cie_mix16

/* Four heads with row-major [time][head] weights.  Keeping the time stride
 * explicit lets the caller flatten the Softmax results without temporary
 * per-head arrays.  The caller supplies one Q38 reciprocal per head, so the
 * arithmetic stays identical to cie_mix16. */
    .balign 64
    .globl cie_mix64
    .type cie_mix64,@function
cie_mix64:
    beqz a2,.Lmix64_done
    vsetivli zero,16,e32,m4,ta,ma
    vmv.v.i v16,0
    vmv.v.i v20,0
    vmv.v.i v24,0
    vmv.v.i v28,0
    vsetivli zero,16,e16,m2,ta,ma
.Lmix64_row:
    vl4re8.v v0,(a0)
    lw t0,0(a1)
    lw t1,4(a1)
    lw t2,8(a1)
    lw t3,12(a1)
    vsext.vf2 v4,v0
    vsext.vf2 v6,v1
    vsext.vf2 v8,v2
    vsext.vf2 v10,v3
    addi a0,a0,64
    addi a1,a1,16
    vwmacc.vx v16,t0,v4
    vwmacc.vx v20,t1,v6
    vwmacc.vx v24,t2,v8
    vwmacc.vx v28,t3,v10
    addi a2,a2,-1
    bnez a2,.Lmix64_row

    lw t0,0(a4)
    lw t1,4(a4)
    lw t2,8(a4)
    lw t3,12(a4)
    vsetivli zero,16,e32,m4,ta,ma
    vsrl.vi v0,v16,31
    vsrl.vi v4,v20,31
    vsrl.vi v8,v24,31
    vsrl.vi v12,v28,31
    vmulh.vx v16,v16,t0
    vmulh.vx v20,v20,t1
    vmulh.vx v24,v24,t2
    vmulh.vx v28,v28,t3
    vsra.vi v16,v16,6
    vsra.vi v20,v20,6
    vsra.vi v24,v24,6
    vsra.vi v28,v28,6
    vadd.vv v16,v16,v0
    vadd.vv v20,v20,v4
    vadd.vv v24,v24,v8
    vadd.vv v28,v28,v12
    vsetivli zero,16,e16,m2,ta,ma
    vnsra.wi v8,v16,0
    vnsra.wi v10,v20,0
    vnsra.wi v12,v24,0
    vnsra.wi v14,v28,0
    vsetivli zero,16,e8,m1,ta,ma
    vnsra.wi v0,v8,0
    vnsra.wi v1,v10,0
    vnsra.wi v2,v12,0
    vnsra.wi v3,v14,0
    vs4r.v v0,(a3)
.Lmix64_done:
    ret
    .size cie_mix64,.-cie_mix64
