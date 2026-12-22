/* Update a 64-element INT16 residual from a Q7 INT32 projection and return
 * the squared norm of the clipped updated residual in a 64-bit scalar. */
    .text
    .balign 16
    .globl cie_residual_sum_sq64
    .type cie_residual_sum_sq64,@function
cie_residual_sum_sq64:
    li t0,-32768
    li t1,32767
    vsetivli zero,1,e64,m1,ta,ma
    vmv.v.i v20,0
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
    vwmul.vv v24,v16,v16
    vsetivli zero,16,e32,m4,ta,ma
    vwredsumu.vs v20,v24,v20
    .endr
    vsetivli zero,1,e64,m1,ta,ma
    vmv.x.s a0,v20
    ret
    .size cie_residual_sum_sq64,.-cie_residual_sum_sq64
