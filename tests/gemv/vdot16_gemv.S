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

.macro DOT64_ROW acc, wbase
    VDOT16_VV    \acc, 0, \wbase
    VDOT16ACC_VV \acc, 1, (\wbase+1)
    VDOT16ACC_VV \acc, 2, (\wbase+2)
    VDOT16ACC_VV \acc, 3, (\wbase+3)
.endm

.macro PACK4_STORE r0, r1, r2, r3, ptr
    vsetivli zero, 2, e32, m1, ta, ma
    vslideup.vi v\r0, v\r1, 1
    vslideup.vi v\r2, v\r3, 1
    vsetivli zero, 2, e64, m1, ta, ma
    vslideup.vi v\r0, v\r2, 1
    vsetivli zero, 4, e32, m1, ta, ma
    vse32.v v\r0, (\ptr)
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

    /* Load 8 rows in two 4-row batches (v4..v15 + v16..v19? No, 8 accumulators in v24..v31, 16 weight regs in v4..v19!) */
    vl4re8.v v4,  (a0)
    vl4re8.v v8,  (a5)
    vl4re8.v v12, (a6)
    vl4re8.v v16, (a7)

    /* Advance base pointer to row 8 */
    addi a0, a0, 512

    DOT64_ROW 24, 4
    DOT64_ROW 25, 8
    DOT64_ROW 26, 12
    DOT64_ROW 27, 16

    vl4re8.v v4,  (t2)
    vl4re8.v v8,  (t3)
    vl4re8.v v12, (t4)
    vl4re8.v v16, (t6)

    DOT64_ROW 28, 4
    DOT64_ROW 29, 8
    DOT64_ROW 30, 12
    DOT64_ROW 31, 16

    /* Load rows 8..11 while rows 0..7 drain, then pack & store 0..7 */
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

    PACK4_STORE 24, 25, 26, 27, a2
    addi a2, a2, 16
    PACK4_STORE 28, 29, 30, 31, a2
    addi a2, a2, 16

    vsetivli zero, 16, e8, m1, ta, ma
    DOT64_ROW 24, 4
    DOT64_ROW 25, 8
    DOT64_ROW 26, 12
    DOT64_ROW 27, 16

    vl4re8.v v4,  (t2)
    vl4re8.v v8,  (t3)
    vl4re8.v v12, (t4)
    vl4re8.v v16, (t6)

    DOT64_ROW 28, 4
    DOT64_ROW 29, 8
    DOT64_ROW 30, 12
    DOT64_ROW 31, 16

    PACK4_STORE 24, 25, 26, 27, a2
    addi a2, a2, 16
    PACK4_STORE 28, 29, 30, 31, a2

    rdcycle t5
    rdinstret t6
    sub t5, t5, t0
    sub t6, t6, t1
    sd t5, 0(a3)
    sd t6, 0(a4)
    ret
    .size cie_gemv_vdot16acc, .-cie_gemv_vdot16acc
