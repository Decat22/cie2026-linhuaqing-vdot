/* VLEN=128. Keep Q in v0..7 while streaming the valid K prefix.
 * v8..11 are consumed before shifting the upper halves into place.
 * v12..15 contain four independent signed INT32 sums.
 */
    .text
    .balign 16
    .globl cie_attention_scores
    .type cie_attention_scores,@function
cie_attention_scores:
    beqz a3,.Ldone
    vsetivli zero,16,e8,m1,ta,ma
    vl4re8.v v0,(a0)
    vslidedown.vi v4,v0,8
    vslidedown.vi v5,v1,8
    vslidedown.vi v6,v2,8
    vslidedown.vi v7,v3,8
.Lscore:
    vl4re8.v v8,(a1)
    addi a1,a1,64
    .irp h,0,1,2,3
    .word (1 << 25) | ((8+\h) << 20) | (\h << 15) | ((12+\h) << 7) | 0x0b
    .endr
    .irp reg,8,9,10,11
    vslidedown.vi v\reg,v\reg,8
    .endr
    .irp h,0,1,2,3
    .word (3 << 25) | ((8+\h) << 20) | ((4+\h) << 15) | ((12+\h) << 7) | 0x0b
    .endr
    vsetivli zero,1,e32,m1,ta,ma
    .irp reg,12,13,14,15
    vse32.v v\reg,(a2)
    addi a2,a2,4
    .endr
    addi a3,a3,-1
    vsetivli zero,16,e8,m1,ta,ma
    bnez a3,.Lscore
.Ldone:
    ret
    .size cie_attention_scores,.-cie_attention_scores
