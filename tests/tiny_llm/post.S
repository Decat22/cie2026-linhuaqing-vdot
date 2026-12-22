/* VLEN=128. Clip before narrowing, using signed min/max and arithmetic
 * shifts so the kernels neither depend on vxrm nor modify vxsat. */
    .text
    .balign 64
.macro CLIP_BYTES dst
    vmax.vx v8,v8,t0
    vmin.vx v8,v8,t1
    vsetivli zero,16,e16,m2,ta,ma
    vnsra.wi v16,v8,0
    vsetivli zero,16,e8,m1,ta,ma
    vnsra.wi v18,v16,0
    vse8.v v18,(\dst)
    addi \dst,\dst,16
.endm

    .globl cie_quant64
    .type cie_quant64,@function
cie_quant64:
    li t0,-128
    li t1,127
    .rept 4
    vsetivli zero,16,e32,m4,ta,ma
    vle32.v v8,(a0)
    addi a0,a0,64
    vsra.vi v8,v8,7
    CLIP_BYTES a1
    .endr
    ret
    .size cie_quant64,.-cie_quant64

    .globl cie_gate128
    .type cie_gate128,@function
cie_gate128:
    li t0,-128
    li t1,127
    li t2,8
.Lgate:
    vsetivli zero,16,e32,m4,ta,ma
    vle32.v v8,(a0)
    vle32.v v12,(a1)
    addi a0,a0,64
    addi a1,a1,64
    vsra.vi v8,v8,7
    vsra.vi v12,v12,7
    vmax.vx v8,v8,zero
    vmul.vv v8,v8,v12
    vsra.vi v8,v8,6
    CLIP_BYTES a2
    addi t2,t2,-1
    bnez t2,.Lgate
    ret
    .size cie_gate128,.-cie_gate128

    .globl cie_residual64
    .type cie_residual64,@function
cie_residual64:
    li t0,-32768
    li t1,32767
    .rept 4
    vsetivli zero,16,e32,m4,ta,ma
    vle32.v v8,(a0)
    vle16.v v12,(a1)
    addi a0,a0,64
    vsra.vi v8,v8,7
    vsext.vf2 v16,v12
    vadd.vv v8,v8,v16
    vmax.vx v8,v8,t0
    vmin.vx v8,v8,t1
    vsetivli zero,16,e16,m2,ta,ma
    vnsra.wi v16,v8,0
    vse16.v v16,(a1)
    addi a1,a1,32
    .endr
    ret
    .size cie_residual64,.-cie_residual64

    .globl cie_sum_sq64
    .type cie_sum_sq64,@function
cie_sum_sq64:
    vsetivli zero,1,e64,m1,ta,ma
    vmv.v.i v20,0
    .rept 4
    vsetivli zero,16,e16,m2,ta,ma
    vle16.v v8,(a0)
    addi a0,a0,32
    vwmul.vv v12,v8,v8
    vsetivli zero,16,e32,m4,ta,ma
    vwredsumu.vs v20,v12,v20
    .endr
    vsetivli zero,1,e64,m1,ta,ma
    vmv.x.s a0,v20
    ret
    .size cie_sum_sq64,.-cie_sum_sq64

    .balign 64
    .globl cie_emb_add64
    .type cie_emb_add64,@function
cie_emb_add64:
    .rept 4
    vsetivli zero,16,e8,m1,ta,ma
    vle8.v v8,(a0)
    vle8.v v10,(a1)
    addi a0,a0,16
    addi a1,a1,16
    vsetivli zero,16,e16,m2,ta,ma
    vsext.vf2 v12,v8
    vsext.vf2 v16,v10
    vadd.vv v12,v12,v16
    vse16.v v12,(a2)
    addi a2,a2,32
    .endr
    ret
    .size cie_emb_add64,.-cie_emb_add64
