/* Four 16-byte heads per position, VLEN=128. Keep Q resident.
 * Each signed product fits i16. Widen to i32 before adding products. */
    .text
    .balign 64
    .globl cie_rvv_attention_scores
    .type cie_rvv_attention_scores,@function
cie_rvv_attention_scores:
    beqz a3,2f
    vsetivli zero,1,e32,m1,ta,ma
    vmv.s.x v24,zero
    vl4re8.v v0,(a0)
1:
    vsetivli zero,16,e8,m1,ta,ma
    vl4re8.v v4,(a1)
    addi a1,a1,64
    vwmul.vv v8,v0,v4
    vwmul.vv v10,v1,v5
    vwmul.vv v12,v2,v6
    vwmul.vv v14,v3,v7
    vsetivli zero,16,e16,m2,ta,ma
    vwredsum.vs v16,v8,v24
    vwredsum.vs v17,v10,v24
    vwredsum.vs v18,v12,v24
    vwredsum.vs v19,v14,v24
    vsetivli zero,1,e32,m1,ta,ma
    .irp reg,16,17,18,19
    vse32.v v\reg,(a2)
    addi a2,a2,4
    .endr
    addi a3,a3,-1
    bnez a3,1b
2:
    ret
    .size cie_rvv_attention_scores,.-cie_rvv_attention_scores
