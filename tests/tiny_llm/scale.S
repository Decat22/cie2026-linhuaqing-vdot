/* VLEN=128. Take the high 32 product bits, then shift by
 * (shift - 32). Only the small-divisor path requires a full product. */
    .text
    .balign 64
    .globl cie_scale64
    .type cie_scale64,@function
cie_scale64:
    addi t3,a4,-32
    bltz t3,.Lsmall
    li t0,-128
    li t1,127
    li t2,2
    li t4,32
.Lpair:
    vsetvli zero,t4,e16,m4,ta,ma
    vl4re16.v v8,(a0)
    vl2re8.v v4,(a1)
    addi a0,a0,64
    addi a1,a1,32
    vsext.vf2 v12,v4
    vwmul.vv v16,v8,v12
    vsetvli zero,t4,e32,m8,ta,ma
    /* Arithmetic shifts compose. The high word already supplies
     * 32 shift bits. Restore C truncation with the sign of x*w. */
    vmulh.vx v24,v16,a3
    vsrl.vi v8,v16,31
    beqz t3,.Lshift32
    vsra.vx v24,v24,t3
.Lshift32:
    vadd.vv v16,v24,v8
    vmax.vx v16,v16,t0
    vmin.vx v16,v16,t1
    vsetvli zero,t4,e16,m4,ta,ma
    vnsra.wi v12,v16,0
    vsetvli zero,t4,e8,m2,ta,ma
    vnsra.wi v4,v12,0
    vs2r.v v4,(a2)
    addi a2,a2,32
    addi t2,t2,-1
    bnez t2,.Lpair
    ret
.Lsmall:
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

/* Saturating narrowing variant for callers that already bracket vcsr. */
    .balign 64
    .globl cie_scale64_raw
    .type cie_scale64_raw,@function
cie_scale64_raw:
    addi t3,a4,-32
    bltz t3,.Lraw_small
    li t2,2
    li t4,32
.Lraw_pair:
    vsetvli zero,t4,e16,m4,ta,ma
    vl4re16.v v8,(a0)
    vl2re8.v v4,(a1)
    addi a0,a0,64
    addi a1,a1,32
    vsext.vf2 v12,v4
    vwmul.vv v16,v8,v12
    vsetvli zero,t4,e32,m8,ta,ma
    vmulh.vx v24,v16,a3
    vsrl.vi v8,v16,31
    beqz t3,.Lraw_shift32
    vsra.vx v24,v24,t3
.Lraw_shift32:
    vadd.vv v16,v24,v8
    vsetvli zero,t4,e16,m4,ta,ma
    vnclip.wi v12,v16,0
    vsetvli zero,t4,e8,m2,ta,ma
    vnclip.wi v4,v12,0
    vs2r.v v4,(a2)
    addi a2,a2,32
    addi t2,t2,-1
    bnez t2,.Lraw_pair
    ret
.Lraw_small:
    li t2,4
.Lraw_scale:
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
    vsetivli zero,16,e16,m2,ta,ma
    vnclip.wi v12,v16,0
    vsetivli zero,16,e8,m1,ta,ma
    vnclip.wi v10,v12,0
    vse8.v v10,(a2)
    addi a2,a2,16
    addi t2,t2,-1
    bnez t2,.Lraw_scale
    ret
    .size cie_scale64_raw,.-cie_scale64_raw
