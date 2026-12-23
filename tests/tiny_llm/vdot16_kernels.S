/* CIE2026 Tiny-LLM Full-128b vdot16.vv / vdot16acc.vv Kernels
 *
 * Encodings (custom-0 = 0x0b, funct3 = 0x0, vm = 1):
 *   vdot16.vv    vd, vs2, vs1 : funct7 = 0x05
 *   vdot16acc.vv vd, vs2, vs1 : funct7 = 0x07
 *
 * All functions aligned to 64B Kunminghu V2 I-cache line boundary.
 */
    .text

.macro VDOT16_VV vd, vs1, vs2
    .word ((0x05 << 25) | (\vs2 << 20) | (\vs1 << 15) | (\vd << 7) | 0x0b)
.endm

.macro VDOT16ACC_VV vd, vs1, vs2
    .word ((0x07 << 25) | (\vs2 << 20) | (\vs1 << 15) | (\vd << 7) | 0x0b)
.endm

/* K-outer, four independent rows. Even destinations hold the first
 * group of rows, odd destinations the second. x=4 continues an existing
 * 64-byte dot with the high half of a 128-byte row.
 *
 * Reload v8..v23 after their last use. Two pointers load contiguous
 * pairs of 64-byte rows. Four pointers load strided 64-byte halves.
 * Omit all pointers on the last group to avoid an out-of-bounds load. */
.macro DOT4_ROWS acc, r1, r2, r3, x, p0, p1, p2, p3
    .if \x == 0
        VDOT16_VV    \acc, 0, 8
        VDOT16_VV    \r1,  0, 12
        VDOT16_VV    \r2,  0, 16
        VDOT16_VV    \r3,  0, 20
    .else
        VDOT16ACC_VV \acc, 4, 8
        VDOT16ACC_VV \r1,  4, 12
        VDOT16ACC_VV \r2,  4, 16
        VDOT16ACC_VV \r3,  4, 20
    .endif
    .irp k, 1, 2
        VDOT16ACC_VV \acc, (\x+\k), (8+\k)
        VDOT16ACC_VV \r1,  (\x+\k), (12+\k)
        VDOT16ACC_VV \r2,  (\x+\k), (16+\k)
        VDOT16ACC_VV \r3,  (\x+\k), (20+\k)
    .endr
    VDOT16ACC_VV \acc, (\x+3), 11
    .ifnb \p2
        vl4re8.v v8, (\p0)
    .endif
    VDOT16ACC_VV \r1,  (\x+3), 15
    .ifnb \p2
        vl4re8.v v12, (\p1)
    .else
        .ifnb \p0
            vl8re8.v v8, (\p0)
        .endif
    .endif
    VDOT16ACC_VV \r2,  (\x+3), 19
    .ifnb \p2
        vl4re8.v v16, (\p2)
    .endif
    VDOT16ACC_VV \r3,  (\x+3), 23
    .ifnb \p2
        vl4re8.v v20, (\p3)
    .else
        .ifnb \p1
            vl8re8.v v16, (\p1)
        .endif
    .endif
.endm

.macro DOT4 acc, x, p0, p1, p2, p3
    DOT4_ROWS \acc, (\acc+2), (\acc+4), (\acc+6), \x, \p0, \p1, \p2, \p3
.endm

/* With K=64, v4 and v5 are free. Use them and v28..v31 as scratch
 * to pack two four-row groups directly into the requested register pair.
 * This leaves the other pair live across the next eight dot products. */
.macro PACK_Q8 lo, hi
    vslideup.vi v\lo, v28, 4
    vslideup.vi v\hi, v29, 4
    vslideup.vi v30, v4, 4
    vslideup.vi v31, v5, 4
    vslideup.vi v\lo, v30, 8
    vslideup.vi v\hi, v31, 8
.endm

.macro ADVANCE4 p0, p1, p2, p3, stride
    addi \p0, \p0, \stride
    addi \p1, \p1, \stride
    addi \p2, \p2, \stride
    addi \p3, \p3, \stride
.endm

/* INIT loads the activation and the first four rows. PANEL consumes
 * eight rows, decrements a3, and issues the next loads before packing.
 * The last iteration must not touch the following panel. */
.macro INIT64
    vl4re8.v v0, (a1)
    addi a6, a0, 128
    vl8re8.v v8, (a0)
    vl8re8.v v16, (a6)
    /* A nonempty panel has at least eight rows. */
    addi t2, a0, 256
    addi t4, a0, 384
    ld zero, 256(a0)
    ld zero, 384(a0)
.endm

.macro PANEL64
    addi a3, a3, -8
    addi a0, a0, 512
    addi a6, a6, 512
    DOT4 24, 0, t2, t4
    addi t2, t2, 512
    addi t4, t4, 512
    beqz a3, .Llast64\@
    /* Only fetch from the next panel if another eight rows exist. */
    ld zero, 256(a0)
    ld zero, 384(a0)
    DOT4 25, 0, a0, a6
    j .Lnext64_ready\@
.Llast64\@:
    DOT4 25, 0
.Lnext64_ready\@:
.endm

/* A 16-row panel leaves sixteen adjacent int32s in v24..v27.
 * The caller tests a3 >= 16. On exit a3 may include an eight-row tail. */
.macro PANEL64_16
    addi a3, a3, -16
    ld zero, 512(a0)
    ld zero, 640(a0)
    addi a0, a0, 512
    addi a6, a6, 512
    DOT4_ROWS 24, 28, 30, 4, 0, t2, t4
    addi t2, t2, 512
    addi t4, t4, 512
    ld zero, 256(a0)
    ld zero, 384(a0)
    DOT4_ROWS 25, 29, 31, 5, 0, a0, a6
    PACK_Q8 24, 25
    addi a0, a0, 512
    addi a6, a6, 512
    DOT4_ROWS 26, 28, 30, 4, 0, t2, t4
    addi t2, t2, 512
    addi t4, t4, 512
    beqz a3, .Llast16\@
    ld zero, 256(a0)
    ld zero, 384(a0)
    DOT4_ROWS 27, 29, 31, 5, 0, a0, a6
    j .Lpack16\@
.Llast16\@:
    DOT4_ROWS 27, 29, 31, 5, 0
.Lpack16\@:
    PACK_Q8 26, 27
.endm

.macro INIT128
    vl8re8.v v0, (a1)
    addi a5, a0, 128
    addi a6, a0, 256
    addi a7, a0, 384
    vl4re8.v v8,  (a0)
    vl4re8.v v12, (a5)
    vl4re8.v v16, (a6)
    vl4re8.v v20, (a7)
.endm

.macro PANEL128
    addi a3, a3, -8
    addi t2, a0, 64
    addi t3, a5, 64
    addi t4, a6, 64
    addi t5, a7, 64
    DOT4 24, 0, t2, t3, t4, t5
    ADVANCE4 a0, a5, a6, a7, 512
    DOT4 24, 4, a0, a5, a6, a7
    ADVANCE4 t2, t3, t4, t5, 512
    DOT4 25, 0, t2, t3, t4, t5
    ADVANCE4 a0, a5, a6, a7, 512
    beqz a3, .Llast128\@
    ld zero, 64(a0)
    ld zero, 64(a5)
    ld zero, 64(a6)
    ld zero, 64(a7)
    DOT4 25, 4, a0, a5, a6, a7
    j .Lnext128_ready\@
.Llast128\@:
    DOT4 25, 4
.Lnext128_ready\@:
.endm

/* Gate and up use four rows each in the final half panel. */
.macro GATE_UP4
    vsetivli zero, 16, e8, m1, ta, ma
    vl8re8.v v8, (a0)
    vl8re8.v v16, (a6)
    addi a0, a0, 256
    addi a6, a6, 256
    DOT4 24, 0, a1, t2
    addi a1, a1, 256
    addi t2, t2, 256
    DOT4 25, 0
.endm

/* Each dot writes its signed result to the low four bytes. Pack in
 * e8,m1,VL=16 using byte offsets, retaining the dot configuration.
 * The final slide overwrites bytes 8..15, leaving four INT32 results. */
.macro PACK4_PAIR
    vslideup.vi v24, v26, 4
    vslideup.vi v28, v30, 4
    vslideup.vi v25, v27, 4
    vslideup.vi v29, v31, 4
    vslideup.vi v24, v28, 8
    vslideup.vi v25, v29, 8
.endm

.macro PACK4_STORE r0, r1, r2, r3, ptr
    vslideup.vi v\r0, v\r1, 4
    vslideup.vi v\r2, v\r3, 4
    vslideup.vi v\r0, v\r2, 8
    vs1r.v v\r0, (\ptr)
.endm

/* void cie_project64_v16(const int8_t *W, const int8_t *x, int32_t *y, size_t rows)
 * Precondition: rows % 8 == 0
 */
    .balign 64
    .globl cie_project64_v16
    .type cie_project64_v16,@function
cie_project64_v16:
    beqz a3, .Lproj64_done
    vsetivli zero, 16, e8, m1, ta, ma
    INIT64
.Lproj64_loop:
    PANEL64
    PACK4_PAIR
    vs2r.v v24, (a2)
    addi a2, a2, 32
    bnez a3, .Lproj64_loop
.Lproj64_done:
    ret
    .size cie_project64_v16, .-cie_project64_v16

/* void cie_project64_quant_v16(const int8_t *W, const int8_t *x, int8_t *out_i8, size_t rows)
 * Quantize 16 rows together with one e32 to e16 narrowing and an e8 clip.
 * An optional eight-row tail reuses the already loaded first four rows.
 * Precondition: rows % 8 == 0
 */
    .balign 64
    .globl cie_project64_quant_v16_raw
    .type cie_project64_quant_v16_raw,@function
cie_project64_quant_v16_raw:
    beqz a3, .Lp64q_done
    vsetivli zero, 16, e8, m1, ta, ma
    INIT64
    li t1, 16
    bltu a3, t1, .Lp64q_loop
.Lp64q_full:
    PANEL64_16
    vsetivli zero, 16, e16, m2, ta, ma
    vnsra.wi v28, v24, 7
    vsetivli zero, 16, e8, m1, ta, ma
    vnclip.wi v30, v28, 0
    vs1r.v v30, (a2)
    addi a2, a2, 16
    bgeu a3, t1, .Lp64q_full
    beqz a3, .Lp64q_done
.Lp64q_loop:
    PANEL64
    PACK4_PAIR
    /* A 64-element dot shifted by 7 fits in signed INT16. */
    vsetivli zero, 8, e16, m1, ta, ma
    vnsra.wi v26, v24, 7
    vsetivli zero, 8, e8, mf2, ta, ma
    vnclip.wi v27, v26, 0
    vse8.v v27, (a2)
.Lp64q_done:
    ret
    .size cie_project64_quant_v16_raw, .-cie_project64_quant_v16_raw

    .balign 64
    .globl cie_project64_quant_v16
    .type cie_project64_quant_v16,@function
cie_project64_quant_v16:
    csrr t0, vxsat
    mv t6, ra
    jal ra, cie_project64_quant_v16_raw
    csrw vxsat, t0
    jr t6
    .size cie_project64_quant_v16, .-cie_project64_quant_v16

/* void cie_reuse128_v16(const int8_t *W, const int8_t *x, int32_t *y, size_t rows)
 * Full 128B activation x[0..127] stays resident in v0..v7 (single vl8re8.v).
 * Precondition: rows % 8 == 0
 */
    .balign 64
    .globl cie_reuse128_v16
    .type cie_reuse128_v16,@function
cie_reuse128_v16:
    beqz a3, .Lreuse128_done
    vsetivli zero, 16, e8, m1, ta, ma
    INIT128
.Lreuse128_loop:
    PANEL128
    PACK4_PAIR
    vs2r.v v24, (a2)
    addi a2, a2, 32
    bnez a3, .Lreuse128_loop
.Lreuse128_done:
    ret
    .size cie_reuse128_v16, .-cie_reuse128_v16

/* void cie_attention_scores_v16(const int8_t *q, const int8_t *k_cache, int32_t *out, size_t pos_count)
 * 4 heads x 16B = 64B Q resident in v0..v3. Each K pos = 1x vl4re8.v + 4x vdot16.vv before packing.
 */
    .balign 64
    .globl cie_attention_scores_v16
    .type cie_attention_scores_v16,@function
cie_attention_scores_v16:
    beqz a3, .Lscores_v16_done
    vsetivli zero, 16, e8, m1, ta, ma
    vl4re8.v v0, (a0)
.Lscores_v16_loop:
    vl4re8.v v4, (a1)
    addi a1, a1, 64
    VDOT16_VV 8,  0, 4
    VDOT16_VV 9,  1, 5
    VDOT16_VV 10, 2, 6
    VDOT16_VV 11, 3, 7
    PACK4_STORE 8, 9, 10, 11, a2
    addi a2, a2, 16
    addi a3, a3, -1
    bnez a3, .Lscores_v16_loop
.Lscores_v16_done:
    ret
    .size cie_attention_scores_v16, .-cie_attention_scores_v16

/* Even 128 products of (-128)*(-128) give at most 16384 after >> 7.
 * Narrow before adding the signed INT16 residual. vsadd saturates the
 * result, so both callers preserve the incoming sticky vxsat bit. */
.macro RES8_UPDATE ptr
    PACK4_PAIR
    vsetivli zero, 8, e16, m1, ta, ma
    vle16.v v28, (\ptr)
    vnsra.wi v26, v24, 7
    vsadd.vv v26, v26, v28
    vse16.v v26, (\ptr)
.endm

.macro RES16_UPDATE ptr
    vsetivli zero, 16, e16, m2, ta, ma
    vl2re16.v v28, (\ptr)
    vnsra.wi v30, v24, 7
    vsadd.vv v30, v30, v28
    vs2r.v v30, (\ptr)
    addi \ptr, \ptr, 32
    vsetivli zero, 16, e8, m1, ta, ma
.endm

/* void cie_project64_res_v16(const int8_t *W, const int8_t *x, int16_t *x_res, size_t rows) */
    .balign 64
    .globl cie_project64_res_v16_raw
    .type cie_project64_res_v16_raw,@function
cie_project64_res_v16_raw:
    beqz a3, .Lp64r_done
    vsetivli zero, 16, e8, m1, ta, ma
    INIT64
    li t1, 16
    bltu a3, t1, .Lp64r_tail
.Lp64r_full:
    PANEL64_16
    RES16_UPDATE a2
    bgeu a3, t1, .Lp64r_full
    beqz a3, .Lp64r_done
.Lp64r_tail:
    PANEL64
    RES8_UPDATE a2
.Lp64r_done:
    ret
    .size cie_project64_res_v16_raw, .-cie_project64_res_v16_raw

    .balign 64
    .globl cie_project64_res_v16
    .type cie_project64_res_v16,@function
cie_project64_res_v16:
    csrr t0, vxsat
    mv t6, ra
    jal ra, cie_project64_res_v16_raw
    csrw vxsat, t0
    jr t6
    .size cie_project64_res_v16, .-cie_project64_res_v16

/* void cie_reuse128_res_v16(const int8_t *W, const int8_t *x, int16_t *x_res, size_t rows) */
    .balign 64
    .globl cie_reuse128_res_v16_raw
    .type cie_reuse128_res_v16_raw,@function
cie_reuse128_res_v16_raw:
    beqz a3, .Lr128r_done
    vsetivli zero, 16, e8, m1, ta, ma
    INIT128
.Lr128r_loop:
    PANEL128
    RES8_UPDATE a2
    addi a2, a2, 16
    vsetivli zero, 16, e8, m1, ta, ma
    bnez a3, .Lr128r_loop
.Lr128r_done:
    ret
    .size cie_reuse128_res_v16_raw, .-cie_reuse128_res_v16_raw

    .balign 64
    .globl cie_reuse128_res_v16
    .type cie_reuse128_res_v16,@function
cie_reuse128_res_v16:
    csrr t0, vxsat
    mv t6, ra
    jal ra, cie_reuse128_res_v16_raw
    csrw vxsat, t0
    jr t6
    .size cie_reuse128_res_v16, .-cie_reuse128_res_v16

/* void cie_ffn_gate_up_v16(const int8_t *w_gate, const int8_t *w_up, const int8_t *x, int8_t *ffn_hid, size_t rows)
 * Set vxrm=RDN for the signed >> 6 in vnclip and restore vxrm/vxsat on return.
 * Compute eight gates, then eight up projections, packing directly into v24..v27.
 * The last four rows, if present, share a single panel between gate and up.
 * Requires a multiple of four rows.
 */
    .balign 64
    .globl cie_ffn_gate_up_v16_raw
    .type cie_ffn_gate_up_v16_raw,@function
cie_ffn_gate_up_v16_raw:
    beqz a4, .Lffn_gu_done
    vsetivli zero, 16, e8, m1, ta, ma
    vl4re8.v v0, (a2)
    addi a6, a0, 128
    addi t2, a1, 128
    li t5, 8
    bltu a4, t5, .Lffn_gu_tail
    addi a5, a0, 256
    addi a7, a0, 384
    addi t3, a1, 256
    addi t4, a1, 384
    vl8re8.v v8, (a0)
    vl8re8.v v16, (a6)
.Lffn_gu_loop:
    vsetivli zero, 16, e8, m1, ta, ma
    addi a4, a4, -8
    /* Even a final four-row tail has both of these cache lines. */
    beqz a4, .Lffn_no_prefetch
    ld zero, 512(a0)
    ld zero, 640(a0)
    ld zero, 512(a1)
    ld zero, 640(a1)
.Lffn_no_prefetch:
    addi a0, a0, 512
    addi a6, a6, 512
    DOT4_ROWS 24, 28, 30, 4, 0, a5, a7
    addi a5, a5, 512
    addi a7, a7, 512
    DOT4_ROWS 25, 29, 31, 5, 0, a1, t2
    PACK_Q8 24, 25
    addi a1, a1, 512
    addi t2, t2, 512
    DOT4_ROWS 26, 28, 30, 4, 0, t3, t4
    addi t3, t3, 512
    addi t4, t4, 512
    bltu a4, t5, .Lffn_gu_last
    DOT4_ROWS 27, 29, 31, 5, 0, a0, a6
    j .Lffn_gu_pack
.Lffn_gu_last:
    DOT4_ROWS 27, 29, 31, 5, 0
.Lffn_gu_pack:
    PACK_Q8 26, 27
    vsetivli zero, 8, e16, m1, ta, ma
    vnsra.wi v6, v24, 7
    vnsra.wi v26, v26, 7
    vmax.vx v6, v6, zero
    vwmul.vv v24, v26, v6
    vnclip.wi v26, v24, 6
    vsetivli zero, 8, e8, mf2, ta, ma
    vnclip.wi v27, v26, 0
    vse8.v v27, (a3)
    addi a3, a3, 8
    bgeu a4, t5, .Lffn_gu_loop
.Lffn_gu_tail:
    beqz a4, .Lffn_gu_done
    GATE_UP4
    PACK4_PAIR
    vsetivli zero, 4, e32, m1, ta, ma
    vsra.vi v24, v24, 7
    vsra.vi v25, v25, 7
    vmax.vx v24, v24, zero
    vmul.vv v24, v24, v25
    vsetivli zero, 4, e16, m1, ta, ma
    vnclip.wi v26, v24, 6
    vsetivli zero, 4, e8, mf2, ta, ma
    vnclip.wi v27, v26, 0
    vse8.v v27, (a3)
.Lffn_gu_done:
    ret
    .size cie_ffn_gate_up_v16_raw, .-cie_ffn_gate_up_v16_raw

    .balign 64
    .globl cie_ffn_gate_up_v16
    .type cie_ffn_gate_up_v16,@function
cie_ffn_gate_up_v16:
    csrrwi t0, vcsr, 4
    mv t6, ra
    jal ra, cie_ffn_gate_up_v16_raw
    csrw vcsr, t0
    jr t6
    .size cie_ffn_gate_up_v16, .-cie_ffn_gate_up_v16
