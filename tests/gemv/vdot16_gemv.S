/* CIE2026 16x64 INT8 GEMV — Full-128b vdot16.vv / vdot16acc.vv Kernel
 *
 * Instruction encodings (custom-0 = 0x0b, funct3 = 0x0, vm = 1):
 *   vdot16.vv    vd, vs2, vs1 : funct7 = 0x05
 *   vdot16acc.vv vd, vs2, vs1 : funct7 = 0x07
 *
 * Register allocation (LMUL = m1, 32 VPRs, 0 vslidedown.vi):
 *   v0..v3   : 64B activation x[0..63] (single vl4re8.v, read-only)
 *   v4..v19  : four 64-byte weight rows, refilled on their final use
 *   v24..v31 : eight row accumulators, reused for the second half
 *
 * 16 vdot16 + 48 vdot16acc. Only output packing uses vslideup.
 */
    .text
    .balign 64

.macro VDOT16_VV vd, vs1, vs2
    .word ((0x05 << 25) | (\vs2 << 20) | (\vs1 << 15) | (\vd << 7) | 0x0b)
.endm

.macro VDOT16ACC_VV vd, vs1, vs2
    .word ((0x07 << 25) | (\vs2 << 20) | (\vs1 << 15) | (\vd << 7) | 0x0b)
.endm

/* Keep e8,m1,VL=16. Offset 4 joins pairs of words, offset 8 joins pairs
 * of pairs. Pack and retire a group while the opposite registers are live. */
.macro PACK_EVEN
    vslideup.vi v24, v26, 4
    vslideup.vi v28, v30, 4
    vslideup.vi v24, v28, 8
.endm

.macro PACK_ODD
    vslideup.vi v25, v27, 4
    vslideup.vi v29, v31, 4
    vslideup.vi v25, v29, 8
.endm

/* Four independent accumulators, one per weight row. Refill each
 * row on its last use, except for rows 12..15 at the end of W. */
.macro DOT64_4ROW acc, pack, prev, p0, p1, p2, p3
    VDOT16_VV    \acc,     0, 4
    VDOT16_VV    (\acc+2), 0, 8
    VDOT16_VV    (\acc+4), 0, 12
    VDOT16_VV    (\acc+6), 0, 16
    .ifnb \pack
        \pack
    .endif
    .irp k, 1, 2
        VDOT16ACC_VV \acc,     \k, (4+\k)
        VDOT16ACC_VV (\acc+2), \k, (8+\k)
        VDOT16ACC_VV (\acc+4), \k, (12+\k)
        VDOT16ACC_VV (\acc+6), \k, (16+\k)
        .if \k == 1
            .ifnb \prev
                vs1r.v \prev, (a2)
                addi a2, a2, 16
            .endif
        .endif
    .endr
    VDOT16ACC_VV \acc, 3, 7
    .ifnb \p0
        vl4re8.v v4, (\p0)
    .endif
    VDOT16ACC_VV (\acc+2), 3, 11
    .ifnb \p1
        vl4re8.v v8, (\p1)
    .endif
    VDOT16ACC_VV (\acc+4), 3, 15
    .ifnb \p2
        vl4re8.v v12, (\p2)
    .endif
    VDOT16ACC_VV (\acc+6), 3, 19
    .ifnb \p3
        vl4re8.v v16, (\p3)
    .endif
.endm

    .globl cie_gemv_vdot16acc
    .type cie_gemv_vdot16acc,@function
cie_gemv_vdot16acc:
    li t6, 1536
    csrs mstatus, t6
    rdcycle t0
    rdinstret t1

    vsetivli zero, 16, e8, m1, ta, ma
    vl4re8.v v0, (a1)
    vl4re8.v v4, (a0)
    addi a5, a0, 64
    addi a6, a0, 128
    addi a7, a0, 192
    vl4re8.v v8,  (a5)
    vl4re8.v v12, (a6)
    vl4re8.v v16, (a7)
    addi t2, a0, 256
    addi t3, a0, 320
    addi t4, a0, 384
    addi t6, a0, 448
    addi a0, a0, 512
    DOT64_4ROW 24, , , t2, t3, t4, t6

    addi a5, a0, 64
    addi a6, a0, 128
    addi a7, a0, 192
    DOT64_4ROW 25, PACK_EVEN, v24, a0, a5, a6, a7

    addi t2, a0, 256
    addi t3, a0, 320
    addi t4, a0, 384
    addi t6, a0, 448
    DOT64_4ROW 24, PACK_ODD, v25, t2, t3, t4, t6
    DOT64_4ROW 25, PACK_EVEN, v24
    PACK_ODD
    vs1r.v v25, (a2)

    rdcycle t5
    rdinstret t6
    sub t5, t5, t0
    sub t6, t6, t1
    sd t5, 0(a3)
    sd t6, 0(a4)
    ret
    .size cie_gemv_vdot16acc, .-cie_gemv_vdot16acc
