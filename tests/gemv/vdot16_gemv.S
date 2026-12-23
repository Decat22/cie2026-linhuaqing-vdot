/* CIE2026 16x64 INT8 GEMV — Zero-Slide Full-128b vdot16.vv / vdot16acc.vv Kernel
 *
 * Instruction encodings (custom-0 = 0x0b, funct3 = 0x0, vm = 1):
 *   vdot16.vv    vd, vs2, vs1 : funct7 = 0x05
 *   vdot16acc.vv vd, vs2, vs1 : funct7 = 0x07
 *
 * Register allocation (LMUL = m1, 32 VPRs, 0 vslidedown.vi):
 *   v0..v3   : 64B activation x[0..63] (single vl4re8.v, read-only)
 *   v16..v31 : 16 row accumulators (rows 0..15), resident until compact writeback
 *   v4..v15  : 3 rows x 4 VPRs (192B) streaming weight buffer
 *
 * 64 dot16 ops total (16 vdot16 + 48 vdot16acc), 0 slides, 4x4B packed store.
 */
    .text
    .balign 64

.macro VDOT16_VV vd, vs1, vs2
    .word ((0x05 << 25) | (\vs2 << 20) | (\vs1 << 15) | (\vd << 7) | 0x0b)
.endm

.macro VDOT16ACC_VV vd, vs1, vs2
    .word ((0x07 << 25) | (\vs2 << 20) | (\vs1 << 15) | (\vd << 7) | 0x0b)
.endm

.macro DOT64_4ROW r0, r1, r2, r3, w0, w1, w2, w3, p0, p1, p2, p3
    VDOT16_VV    \r0, 0, \w0
    VDOT16_VV    \r1, 0, \w1
    VDOT16_VV    \r2, 0, \w2
    VDOT16_VV    \r3, 0, \w3
    VDOT16ACC_VV \r0, 1, (\w0+1)
    VDOT16ACC_VV \r1, 1, (\w1+1)
    VDOT16ACC_VV \r2, 1, (\w2+1)
    VDOT16ACC_VV \r3, 1, (\w3+1)
    VDOT16ACC_VV \r0, 2, (\w0+2)
    VDOT16ACC_VV \r1, 2, (\w1+2)
    VDOT16ACC_VV \r2, 2, (\w2+2)
    VDOT16ACC_VV \r3, 2, (\w3+2)
    VDOT16ACC_VV \r0, 3, (\w0+3)
    vl4re8.v v4,  (\p0)
    VDOT16ACC_VV \r1, 3, (\w1+3)
    vl4re8.v v8,  (\p1)
    VDOT16ACC_VV \r2, 3, (\w2+3)
    vl4re8.v v12, (\p2)
    VDOT16ACC_VV \r3, 3, (\w3+3)
    vl4re8.v v16, (\p3)
.endm
.macro DOT64_4ROW_NOPIPE r0, r1, r2, r3, w0, w1, w2, w3
    VDOT16_VV    \r0, 0, \w0
    VDOT16_VV    \r1, 0, \w1
    VDOT16_VV    \r2, 0, \w2
    VDOT16_VV    \r3, 0, \w3
    VDOT16ACC_VV \r0, 1, (\w0+1)
    VDOT16ACC_VV \r1, 1, (\w1+1)
    VDOT16ACC_VV \r2, 1, (\w2+1)
    VDOT16ACC_VV \r3, 1, (\w3+1)
    VDOT16ACC_VV \r0, 2, (\w0+2)
    VDOT16ACC_VV \r1, 2, (\w1+2)
    VDOT16ACC_VV \r2, 2, (\w2+2)
    VDOT16ACC_VV \r3, 2, (\w3+2)
    VDOT16ACC_VV \r0, 3, (\w0+3)
    VDOT16ACC_VV \r1, 3, (\w1+3)
    VDOT16ACC_VV \r2, 3, (\w2+3)
    VDOT16ACC_VV \r3, 3, (\w3+3)
.endm

.macro PACK8_STORE ptr
    vsetivli zero, 2, e32, m1, ta, ma
    vslideup.vi v24, v25, 1
    vslideup.vi v26, v27, 1
    vslideup.vi v28, v29, 1
    vslideup.vi v30, v31, 1
    vsetivli zero, 2, e64, m1, ta, ma
    vslideup.vi v24, v26, 1
    vslideup.vi v28, v30, 1
    vmv1r.v v25, v28
    vsetivli zero, 8, e32, m2, ta, ma
    vse32.v v24, (\ptr)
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

    /* Prepare staggered row pointers for 8-row group 0 */
    addi a5, a0, 64
    addi a6, a0, 128
    addi a7, a0, 192
    addi t2, a0, 256
    addi t3, a0, 320
    addi t4, a0, 384
    addi t6, a0, 448

    vl4re8.v v4,  (a0)
    vl4re8.v v8,  (a5)
    vl4re8.v v12, (a6)
    vl4re8.v v16, (a7)

    /* Advance base pointer to row 8 */
    addi a0, a0, 512

    DOT64_4ROW 24, 25, 26, 27, 4, 8, 12, 16, t2, t3, t4, t6

    /* Pointer setup for rows 8..15 follows the first tail prefetch. */
    addi a5, a0, 64
    addi a6, a0, 128
    addi a7, a0, 192
    addi t2, a0, 256
    addi t3, a0, 320
    addi t4, a0, 384
    addi t6, a0, 448

    DOT64_4ROW 28, 29, 30, 31, 4, 8, 12, 16, a0, a5, a6, a7

    PACK8_STORE a2
    addi a2, a2, 32

    vsetivli zero, 16, e8, m1, ta, ma
    DOT64_4ROW 24, 25, 26, 27, 4, 8, 12, 16, t2, t3, t4, t6
    DOT64_4ROW_NOPIPE 28, 29, 30, 31, 4, 8, 12, 16

    PACK8_STORE a2

    rdcycle t5
    rdinstret t6
    sub t5, t5, t0
    sub t6, t6, t1
    sd t5, 0(a3)
    sd t6, 0(a4)
    ret
    .size cie_gemv_vdot16acc, .-cie_gemv_vdot16acc
