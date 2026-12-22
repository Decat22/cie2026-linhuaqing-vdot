/* VLEN=128. Each lane accumulates exactly two signed halfword squares.
 * The largest pair is 2^31, so reduce the 32-bit lanes as unsigned. */
    .text
    .balign 16
    .globl cie_sum_pair64
    .type cie_sum_pair64,@function
cie_sum_pair64:
    vsetivli zero,16,e16,m2,ta,ma
    vl8re16.v v8,(a0)
    vwmul.vv v16,v8,v8
    vwmul.vv v20,v12,v12
    vwmacc.vv v16,v10,v10
    vwmacc.vv v20,v14,v14
    vsetivli zero,16,e32,m4,ta,ma
    vmv.v.i v24,0
    vwredsumu.vs v25,v16,v24
    vwredsumu.vs v26,v20,v25
    vsetivli zero,1,e64,m1,ta,ma
    vmv.x.s a0,v26
    ret
    .size cie_sum_pair64,.-cie_sum_pair64
