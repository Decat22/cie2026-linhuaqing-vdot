/* User-mode functional check only. Replace an encoded dot with signed
 * scalar multiplies and whole-register transfers. Preserve all GPRs,
 * vl, vtype and vcsr, including when the destination aliases an input.
 * VLEN must be 128. This file is never linked into the AM images. */
.macro TEST_DOT bits:vararg
    .if ((\bits) & 0xf000707f) != 0x0b || ((\bits) & 0x02000000) == 0
        .error "expected an unmasked dot instruction"
    .endif
    addi sp,sp,-80
    sd t0,48(sp)
    sd t1,56(sp)
    sd t2,64(sp)
    sd t3,72(sp)
    csrr t0,vtype
    bltz t0,.Lbad\@
    andi t0,t0,63
    csrr t1,vl
    .if (\bits) & 0x08000000
        bnez t0,.Lbad\@
        li t2,16
    .else
        beqz t0,.Le8\@
        li t2,7
        bne t0,t2,.Lbad\@
.Le8\@:
        li t2,8
    .endif
    bgeu t1,t2,.Lok\@
.Lbad\@:
    unimp
.Lok\@:
    addi t0,sp,16
    addi t1,sp,32
    .irp r,0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31
        .if (((\bits)>>15)&31) == \r
            vs1r.v v\r,(sp)
        .endif
        .if (((\bits)>>20)&31) == \r
            vs1r.v v\r,(t0)
        .endif
        .if (((\bits)>>7)&31) == \r
            vs1r.v v\r,(t1)
        .endif
    .endr
    .if (\bits) & 0x04000000
        lw t3,32(sp)
    .else
        li t3,0
    .endif
.Lsum\@:
    addi t2,t2,-1
    add t1,sp,t2
    lb t0,0(t1)
    lb t1,16(t1)
    mulw t0,t0,t1
    addw t3,t3,t0
    bnez t2,.Lsum\@
    sw t3,0(sp)
    sw zero,4(sp)
    sd zero,8(sp)
    .irp r,0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31
        .if (((\bits)>>7)&31) == \r
            vl1re8.v v\r,(sp)
        .endif
    .endr
    ld t0,48(sp)
    ld t1,56(sp)
    ld t2,64(sp)
    ld t3,72(sp)
    addi sp,sp,80
.endm
