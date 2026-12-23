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

/* Four independent rows share a 64-byte activation. For K=128 the
 * second half (x=4) continues the first half's accumulators. Optional
 * pointers reload each weight group only after its final use. */
.macro DOT4 acc, x, w0, w1, w2, w3, p0, p1, p2, p3
    .if \x == 0
        VDOT16_VV    \acc,     0, \w0
        VDOT16_VV    (\acc+1), 0, \w1
        VDOT16_VV    (\acc+2), 0, \w2
        VDOT16_VV    (\acc+3), 0, \w3
    .else
        VDOT16ACC_VV \acc,     4, \w0
        VDOT16ACC_VV (\acc+1), 4, \w1
        VDOT16ACC_VV (\acc+2), 4, \w2
        VDOT16ACC_VV (\acc+3), 4, \w3
    .endif
    .irp k, 1, 2
        VDOT16ACC_VV \acc,     (\x+\k), (\w0+\k)
        VDOT16ACC_VV (\acc+1), (\x+\k), (\w1+\k)
        VDOT16ACC_VV (\acc+2), (\x+\k), (\w2+\k)
        VDOT16ACC_VV (\acc+3), (\x+\k), (\w3+\k)
    .endr
    VDOT16ACC_VV \acc, (\x+3), (\w0+3)
    .ifnb \p0
        vl4re8.v v\w0, (\p0)
    .endif
    VDOT16ACC_VV (\acc+1), (\x+3), (\w1+3)
    .ifnb \p1
        vl4re8.v v\w1, (\p1)
    .endif
    VDOT16ACC_VV (\acc+2), (\x+3), (\w2+3)
    .ifnb \p2
        vl4re8.v v\w2, (\p2)
    .endif
    VDOT16ACC_VV (\acc+3), (\x+3), (\w3+3)
    .ifnb \p3
        vl4re8.v v\w3, (\p3)
    .endif
.endm

.macro ADVANCE4 p0, p1, p2, p3, stride
    addi \p0, \p0, \stride
    addi \p1, \p1, \stride
    addi \p2, \p2, \stride
    addi \p3, \p3, \stride
.endm

/* Second panel is rows 4..7 for projection, or rows 0..3 of W_up for FFN. */
.macro PANEL64 p0, p1, p2, p3, stride
    vsetivli zero, 16, e8, m1, ta, ma
    vl4re8.v v4,  (a0)
    vl4re8.v v8,  (a5)
    vl4re8.v v12, (a6)
    vl4re8.v v16, (a7)
    ADVANCE4 a0, a5, a6, a7, \stride
    DOT4 24, 0, 4, 8, 12, 16, \p0, \p1, \p2, \p3
    ADVANCE4 \p0, \p1, \p2, \p3, \stride
    DOT4 28, 0, 4, 8, 12, 16
.endm

.macro PANEL128
    vsetivli zero, 16, e8, m1, ta, ma
    vl4re8.v v8,  (a0)
    vl4re8.v v12, (a5)
    vl4re8.v v16, (a6)
    vl4re8.v v20, (a7)
    addi t2, a0, 64
    addi t3, a5, 64
    addi t4, a6, 64
    addi t5, a7, 64
    DOT4 24, 0, 8, 12, 16, 20, t2, t3, t4, t5
    ADVANCE4 a0, a5, a6, a7, 512
    DOT4 24, 4, 8, 12, 16, 20, a0, a5, a6, a7
    ADVANCE4 t2, t3, t4, t5, 512
    DOT4 28, 0, 8, 12, 16, 20, t2, t3, t4, t5
    ADVANCE4 a0, a5, a6, a7, 512
    DOT4 28, 4, 8, 12, 16, 20
.endm

.macro PACK4_PAIR
    vsetivli zero, 2, e32, m1, ta, ma
    vslideup.vi v24, v25, 1
    vslideup.vi v26, v27, 1
    vslideup.vi v28, v29, 1
    vslideup.vi v30, v31, 1
    vsetivli zero, 2, e64, m1, ta, ma
    vslideup.vi v24, v26, 1
    vslideup.vi v28, v30, 1
.endm

.macro PACK8
    PACK4_PAIR
    vmv1r.v v25, v28
    vsetivli zero, 8, e32, m2, ta, ma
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

/* void cie_project64_v16(const int8_t *W, const int8_t *x, int32_t *y, size_t rows)
 * Precondition: rows > 0 && (rows % 8 == 0)
 */
    .balign 64
    .globl cie_project64_v16
    .type cie_project64_v16,@function
cie_project64_v16:
    vsetivli zero, 16, e8, m1, ta, ma
    vl4re8.v v0, (a1)
    addi a5, a0, 64
    addi a6, a0, 128
    addi a7, a0, 192
    addi t2, a0, 256
    addi t3, a0, 320
    addi t4, a0, 384
    addi t5, a0, 448
.Lproj64_loop:
    PANEL64 t2, t3, t4, t5, 512
    PACK8
    vse32.v v24, (a2)
    addi a2, a2, 32
    addi a3, a3, -8
    bnez a3, .Lproj64_loop
    ret
    .size cie_project64_v16, .-cie_project64_v16

/* void cie_project64_quant_v16(const int8_t *W, const int8_t *x, int8_t *out_i8, size_t rows)
 * Fuses 8-row GEMV + (>> 7) + clamp_i8 + packed 8B store in registers, eliminating proj_buf round-trip.
 * Precondition: rows > 0 && (rows % 8 == 0)
 */
    .balign 64
    .globl cie_project64_quant_v16
    .type cie_project64_quant_v16,@function
cie_project64_quant_v16:
    li t0, -128
    li t1, 127
    vsetivli zero, 16, e8, m1, ta, ma
    vl4re8.v v0, (a1)
    addi a5, a0, 64
    addi a6, a0, 128
    addi a7, a0, 192
    addi t2, a0, 256
    addi t3, a0, 320
    addi t4, a0, 384
    addi t5, a0, 448
.Lp64q_loop:
    PANEL64 t2, t3, t4, t5, 512
    PACK8
    vsra.vi v24, v24, 7
    vmax.vx v24, v24, t0
    vmin.vx v24, v24, t1
    vsetivli zero, 8, e16, m1, ta, ma
    vnsra.wi v26, v24, 0
    vsetivli zero, 8, e8, mf2, ta, ma
    vnsra.wi v27, v26, 0
    vse8.v v27, (a2)
    addi a2, a2, 8

    addi a3, a3, -8
    bnez a3, .Lp64q_loop
    ret
    .size cie_project64_quant_v16, .-cie_project64_quant_v16

/* void cie_reuse128_v16(const int8_t *W, const int8_t *x, int32_t *y, size_t rows)
 * Full 128B activation x[0..127] stays resident in v0..v7 (single vl8re8.v).
 * Precondition: rows > 0 && (rows % 8 == 0)
 */
    .balign 64
    .globl cie_reuse128_v16
    .type cie_reuse128_v16,@function
cie_reuse128_v16:
    vsetivli zero, 16, e8, m1, ta, ma
    vl8re8.v v0, (a1)
    addi a5, a0, 128
    addi a6, a0, 256
    addi a7, a0, 384
.Lreuse128_loop:
    PANEL128
    PACK8
    vse32.v v24, (a2)
    addi a2, a2, 32
    addi a3, a3, -8
    bnez a3, .Lreuse128_loop
    ret
    .size cie_reuse128_v16, .-cie_reuse128_v16

/* void cie_attention_scores_v16(const int8_t *q, const int8_t *k_cache, int32_t *out, size_t pos_count)
 * 4 heads x 16B = 64B Q resident in v0..v3. Each K pos = 1x vl4re8.v + 4x vdot16.vv (0 slides, 0 acc!).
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
    vsetivli zero, 16, e8, m1, ta, ma
    bnez a3, .Lscores_v16_loop
.Lscores_v16_done:
    ret
    .size cie_attention_scores_v16, .-cie_attention_scores_v16

/* Helper macro: add 8x INT32 in v24..v31 (after >>7) to 8x INT16 at (ptr), clamp_i16, store back */
.macro RES8_UPDATE ptr
    PACK8
    vle16.v v26, (\ptr)
    vsra.vi v24, v24, 7
    vsext.vf2 v28, v26
    vadd.vv v24, v24, v28
    vmax.vx v24, v24, t0
    vmin.vx v24, v24, t1
    vsetivli zero, 8, e16, m1, ta, ma
    vnsra.wi v26, v24, 0
    vse16.v v26, (\ptr)
.endm

/* void cie_project64_res_v16(const int8_t *W, const int8_t *x, int16_t *x_res, size_t rows) */
    .balign 64
    .globl cie_project64_res_v16
    .type cie_project64_res_v16,@function
cie_project64_res_v16:
    li t0, -32768
    li t1, 32767
    vsetivli zero, 16, e8, m1, ta, ma
    vl4re8.v v0, (a1)
    addi a5, a0, 64
    addi a6, a0, 128
    addi a7, a0, 192
    addi t2, a0, 256
    addi t3, a0, 320
    addi t4, a0, 384
    addi t5, a0, 448
.Lp64r_loop:
    PANEL64 t2, t3, t4, t5, 512
    RES8_UPDATE a2
    addi a2, a2, 16
    addi a3, a3, -8
    bnez a3, .Lp64r_loop
    ret
    .size cie_project64_res_v16, .-cie_project64_res_v16

/* void cie_reuse128_res_v16(const int8_t *W, const int8_t *x, int16_t *x_res, size_t rows) */
    .balign 64
    .globl cie_reuse128_res_v16
    .type cie_reuse128_res_v16,@function
cie_reuse128_res_v16:
    li t0, -32768
    li t1, 32767
    vsetivli zero, 16, e8, m1, ta, ma
    vl8re8.v v0, (a1)
    addi a5, a0, 128
    addi a6, a0, 256
    addi a7, a0, 384
.Lr128r_loop:
    PANEL128
    RES8_UPDATE a2
    addi a2, a2, 16
    addi a3, a3, -8
    bnez a3, .Lr128r_loop
    ret
    .size cie_reuse128_res_v16, .-cie_reuse128_res_v16

/* void cie_ffn_gate_up_v16(const int8_t *w_gate, const int8_t *w_up, const int8_t *x, int8_t *ffn_hid, size_t rows)
 * Computes 4 rows of W_gate and 4 rows of W_up per iteration, fuses ReLU(g>>7)*(u>>7)>>6 -> clamp_i8 -> 4B store!
 * Eliminates 8 KiB of proj_buf/up_buf stack round-trips per step.
 */
    .balign 64
    .globl cie_ffn_gate_up_v16
    .type cie_ffn_gate_up_v16,@function
cie_ffn_gate_up_v16:
    li t0, -128
    li t1, 127
    vsetivli zero, 16, e8, m1, ta, ma
    vl4re8.v v0, (a2)
    addi a5, a0, 64
    addi a6, a0, 128
    addi a7, a0, 192
    addi t2, a1, 64
    addi t3, a1, 128
    addi t4, a1, 192
.Lffn_gu_loop:
    PANEL64 a1, t2, t3, t4, 256
    PACK4_PAIR
    vsetivli zero, 4, e32, m1, ta, ma
    vsra.vi v24, v24, 7
    vsra.vi v28, v28, 7
    vmax.vx v24, v24, zero
    vmul.vv v24, v24, v28
    vsra.vi v24, v24, 6
    vmax.vx v24, v24, t0
    vmin.vx v24, v24, t1
    vsetivli zero, 4, e16, m1, ta, ma
    vnsra.wi v26, v24, 0
    vsetivli zero, 4, e8, mf2, ta, ma
    vnsra.wi v27, v26, 0
    vse8.v v27, (a3)
    addi a3, a3, 4

    addi a4, a4, -4
    bnez a4, .Lffn_gu_loop
    ret
    .size cie_ffn_gate_up_v16, .-cie_ffn_gate_up_v16
