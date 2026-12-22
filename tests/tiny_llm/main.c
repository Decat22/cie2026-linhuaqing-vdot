#include <stdint.h>
#include <stddef.h>
#include <klib.h>
#include "projection.h"
#include "scores.h"
#include "fixed_point.h"
#include "post.h"
#include "scale.h"
#include "mix.h"

/*
 * CIE2026 Finals — 2-Layer INT8 Quantized Llama-Architecture Mini-LLM
 *                  Autoregressive Token-Generation Benchmark on Kunminghu V2
 *
 * Model Hyperparameters:
 *   - n_layers   = 2 Transformer Decoder blocks
 *   - d_model    = 64  (n_heads = 4, head_dim = 16)
 *   - d_ff       = 128 (SwiGLU / ReLU-Gated FFN: W_gate, W_up, W_down)
 *   - vocab_size = 32
 *   - gen_steps  = 4 autoregressive tokens with causal KV-Cache
 *   - Total INT8 parameters: 86,848 weights (83,968 GEMV + 2,560 embedding + 320 RMS)
 *   - Total dot8 operations per 4-token generation: 42,144 dot8 equivalents (41,984 projection + 160 QK)
 *
 * Compares 4 End-to-End Execution Backends (asserting 100% bit-exact logits & tokens):
 *   0. Scalar C Golden Reference
 *   1. Optimized Standard RVV 1.0 Baseline (2-row tiled vwmul.vv + vwredsum.vs)
 *   2. Custom vdot.vv Backend (2-row tiled 128b vle8.v + vslidedown.vi + vdot.vv)
 *   3. Custom Fused vdot.vv + vdotacc.vv Backend (tiled projections and four-head scores)
 */

#include "model_weights.h"

typedef enum {
    BACKEND_SCALAR  = 0,
    BACKEND_RVV     = 1,
    BACKEND_VDOT    = 2,
    BACKEND_VDOTACC = 3
} BackendKind;

/* KV-Cache per run */
static int8_t k_cache[N_LAYERS][MAX_SEQ][D_MODEL]    __attribute__((aligned(16)));
static int8_t v_cache[N_LAYERS][MAX_SEQ][D_MODEL]    __attribute__((aligned(16)));

static inline uint64_t read_mcycle(void) {
    uint64_t v;
    __asm__ volatile ("rdcycle %0" : "=r"(v) :: "memory");
    return v;
}

static inline uint64_t read_minstret(void) {
    uint64_t v;
    __asm__ volatile ("rdinstret %0" : "=r"(v) :: "memory");
    return v;
}

static inline int8_t clamp_i8(int32_t v) {
    if (v > 127)  return 127;
    if (v < -128) return -128;
    return (int8_t)v;
}

static inline int16_t clamp_i16(int32_t v) {
    if (v > 32767)  return 32767;
    if (v < -32768) return -32768;
    return (int16_t)v;
}

static uint32_t isqrt_u32(uint32_t n) {
    if (n == 0) return 1;
    uint32_t x = n;
    uint32_t y = (x + 1u) >> 1;
    while (y < x) {
        x = y;
        y = (x + n / x) >> 1;
    }
    return x > 0 ? x : 1;
}

/* ============================================================
 * Backend 0: Scalar C Golden GEMV
 * ============================================================ */
static void gemv_scalar(const int8_t *W, const int8_t *x, int32_t *y, size_t M, size_t K) {
    for (size_t m = 0; m < M; m++) {
        const int8_t *row = W + m * K;
        int32_t acc = 0;
        for (size_t k = 0; k < K; k++) {
            acc += (int32_t)row[k] * (int32_t)x[k];
        }
        y[m] = acc;
    }
}

/* ============================================================
 * Backend 1: Optimized 2-Row Tiled Standard RVV 1.0 GEMV
 * ============================================================ */
static void gemv_rvv_tiled(const int8_t *W, const int8_t *x, int32_t *y, size_t M, size_t K) {
    for (size_t m = 0; m < M; m += 2) {
        const int8_t *w0 = W + m * K;
        const int8_t *w1 = w0 + K;
        const int8_t *px = x;
        size_t n16 = K >> 4;
        int32_t r0, r1;
        __asm__ volatile (
            "vsetivli zero, 1, e32, m1, ta, ma\n\t"
            "vmv.v.i  v24, 0\n\t"
            "vmv.v.i  v26, 0\n\t"
            "1:\n\t"
            "vsetivli zero, 8, e8, mf2, ta, ma\n\t"
            "vle8.v   v1, (%[px])\n\t"
            "addi     t0, %[px], 8\n\t"
            "vle8.v   v2, (t0)\n\t"
            "vle8.v   v3, (%[w0])\n\t"
            "addi     t1, %[w0], 8\n\t"
            "vle8.v   v4, (t1)\n\t"
            "vle8.v   v5, (%[w1])\n\t"
            "addi     t2, %[w1], 8\n\t"
            "vle8.v   v6, (t2)\n\t"
            "addi     %[px], %[px], 16\n\t"
            "addi     %[w0], %[w0], 16\n\t"
            "addi     %[w1], %[w1], 16\n\t"
            "vwmul.vv v8,  v1, v3\n\t"
            "vwmul.vv v9,  v2, v4\n\t"
            "vwmul.vv v10, v1, v5\n\t"
            "vwmul.vv v11, v2, v6\n\t"
            "vsetivli zero, 8, e16, m1, ta, ma\n\t"
            "vwredsum.vs v25, v8,  v24\n\t"
            "vwredsum.vs v27, v10, v26\n\t"
            "vwredsum.vs v24, v9,  v25\n\t"
            "vwredsum.vs v26, v11, v27\n\t"
            "addi     %[n], %[n], -1\n\t"
            "bnez     %[n], 1b\n\t"
            "vsetivli zero, 1, e32, m1, ta, ma\n\t"
            "vmv.x.s  %[r0], v24\n\t"
            "vmv.x.s  %[r1], v26\n\t"
            : [w0] "+r"(w0), [w1] "+r"(w1), [px] "+r"(px), [n] "+r"(n16),
              [r0] "=r"(r0), [r1] "=r"(r1)
            :
            : "t0", "t1", "t2",
              "v1", "v2", "v3", "v4", "v5", "v6",
              "v8", "v9", "v10", "v11", "v24", "v25", "v26", "v27", "memory"
        );
        y[m]     = r0;
        y[m + 1] = r1;
    }
}

/* ============================================================
 * Backend 2: 2-Row Tiled Custom vdot.vv GEMV (requires e32 vadd.vv per chunk)
 * ============================================================ */
static void gemv_vdot_only(const int8_t *W, const int8_t *x, int32_t *y, size_t M, size_t K) {
    for (size_t m = 0; m < M; m += 2) {
        const int8_t *w0 = W + m * K;
        const int8_t *w1 = w0 + K;
        const int8_t *px = x;
        size_t n16 = K >> 4;
        int32_t r0, r1;
        __asm__ volatile (
            "vsetivli zero, 1, e32, m1, ta, ma\n\t"
            "vmv.v.i  v24, 0\n\t"
            "vmv.v.i  v26, 0\n\t"
            "1:\n\t"
            "vsetivli zero, 16, e8, m1, ta, ma\n\t"
            "vle8.v   v4,  (%[px])\n\t"
            "vle8.v   v8,  (%[w0])\n\t"
            "vle8.v   v10, (%[w1])\n\t"
            "addi     %[px], %[px], 16\n\t"
            "addi     %[w0], %[w0], 16\n\t"
            "addi     %[w1], %[w1], 16\n\t"
            "vslidedown.vi v5,  v4,  8\n\t"
            "vslidedown.vi v9,  v8,  8\n\t"
            "vslidedown.vi v11, v10, 8\n\t"
            XS_ASM_VDOT_VV(v12, v4, v8)
            XS_ASM_VDOT_VV(v14, v4, v10)
            XS_ASM_VDOT_VV(v13, v5, v9)
            XS_ASM_VDOT_VV(v15, v5, v11)
            "vsetivli zero, 1, e32, m1, ta, ma\n\t"
            "vadd.vv  v12, v12, v13\n\t"
            "vadd.vv  v14, v14, v15\n\t"
            "vadd.vv  v24, v24, v12\n\t"
            "vadd.vv  v26, v26, v14\n\t"
            "addi     %[n], %[n], -1\n\t"
            "bnez     %[n], 1b\n\t"
            "vmv.x.s  %[r0], v24\n\t"
            "vmv.x.s  %[r1], v26\n\t"
            : [w0] "+r"(w0), [w1] "+r"(w1), [px] "+r"(px), [n] "+r"(n16),
              [r0] "=r"(r0), [r1] "=r"(r1)
            :
            : "v4", "v5", "v8", "v9", "v10", "v11",
              "v12", "v13", "v14", "v15", "v24", "v26", "memory"
        );
        y[m]     = r0;
        y[m + 1] = r1;
    }
}

static inline void dispatch_gemv(
    BackendKind kind, const int8_t *W, const int8_t *x, int32_t *y, size_t M, size_t K
) {
    switch (kind) {
        case BACKEND_SCALAR:  gemv_scalar(W, x, y, M, K); break;
        case BACKEND_RVV:     gemv_rvv_tiled(W, x, y, M, K); break;
        case BACKEND_VDOT:    gemv_vdot_only(W, x, y, M, K); break;
        case BACKEND_VDOTACC: gemv_projection(W, x, y, M, K); break;
    }
}

static inline int32_t dispatch_dot16(BackendKind kind, const int8_t *a, const int8_t *b) {
    if (kind == BACKEND_SCALAR) {
        int32_t s = 0;
        for (int i = 0; i < 16; i++) s += (int32_t)a[i] * (int32_t)b[i];
        return s;
    } else if (kind == BACKEND_RVV) {
        return xs_dot_i8_rvv(a, b, 16);
    } else if (kind == BACKEND_VDOT) {
        return xs_dot_i8_vdot(a, b, 16);
    } else {
        return xs_dot_i8_vdotacc(a, b, 16);
    }
}

/* Integer RMSNorm -> quantized INT8 activations */
static uint64_t scalar_sum_sq(const int16_t *x) {
    uint64_t sum_sq = 0;
    for (int i = 0; i < D_MODEL; i++) {
        int32_t xi = x[i];
        sum_sq += (uint32_t)(xi * xi);
    }
    return sum_sq;
}

static void rmsnorm_quant_i8(BackendKind kind, const int16_t *x, const int8_t *weight, int8_t *out) {
    uint64_t sum_sq = kind == BACKEND_SCALAR ? scalar_sum_sq(x) : cie_sum_sq64(x);
    uint32_t mean_sq = (sum_sq >> 6) + 1u;
    uint32_t rms = isqrt_u32(mean_sq);
    if (kind != BACKEND_SCALAR) {
        int shift = scale_shift(rms);
        cie_scale64(x, weight, out, scale_multiplier(rms, shift), shift);
        return;
    }
    int64_t inv_rms = row_reciprocal(rms);
    for (int i = 0; i < D_MODEL; i++) {
        int32_t scaled = row_quotient((int32_t)x[i] * weight[i], inv_rms);
        out[i] = clamp_i8(scaled);
    }
}

/* Integer piecewise exp approximation for causal softmax */
static uint32_t exp_approx_q8(int32_t diff) {
    /* diff <= 0 */
    if (diff <= -32) return 1u;
    int32_t x = 32 + diff; /* 1..32 */
    return (uint32_t)(x * x); /* 1..1024 */
}

_Static_assert(D_MODEL == 64 && D_FF == 128, "vector postprocessing dimensions");

static inline void quantize(BackendKind kind, const int32_t *src, int8_t *dst) {
    if (kind != BACKEND_SCALAR) {
        cie_quant64(src, dst);
        return;
    }
    for (int i = 0; i < D_MODEL; i++) dst[i] = clamp_i8(src[i] >> 7);
}

static inline void add_residual(BackendKind kind, const int32_t *src, int16_t *dst) {
    if (kind != BACKEND_SCALAR) {
        cie_residual64(src, dst);
        return;
    }
    for (int i = 0; i < D_MODEL; i++)
        dst[i] = clamp_i16((int32_t)dst[i] + (src[i] >> 7));
}

/* Single autoregressive Transformer forward step at sequence position `pos` */
static int forward_llama_step(
    BackendKind kind, int token_id, int pos, int32_t *out_logits
) {
    int16_t x_res[D_MODEL]       __attribute__((aligned(16)));
    int8_t  x_norm[D_MODEL]      __attribute__((aligned(16)));
    int32_t proj_buf[D_FF]       __attribute__((aligned(16)));
    int32_t up_buf[D_FF]         __attribute__((aligned(16)));
    int8_t  q_vec[D_MODEL]       __attribute__((aligned(16)));
    int8_t  ctx_vec[D_MODEL]     __attribute__((aligned(16)));
    int8_t  ffn_hid[D_FF]        __attribute__((aligned(16)));

    for (int i = 0; i < D_MODEL; i++) {
        x_res[i] = (int16_t)tok_emb[token_id][i] + (int16_t)pos_emb[pos][i];
    }

    for (int l = 0; l < N_LAYERS; l++) {
        /* 1. Pre-Attention RMSNorm */
        rmsnorm_quant_i8(kind, x_res, rms_att_w[l], x_norm);

        /* 2. Q, K, V INT8 Linear Projections (3 x 64x64 GEMV) */
        dispatch_gemv(kind, &w_q[l][0][0], x_norm, proj_buf, D_MODEL, D_MODEL);
        quantize(kind, proj_buf, q_vec);

        dispatch_gemv(kind, &w_k[l][0][0], x_norm, proj_buf, D_MODEL, D_MODEL);
        quantize(kind, proj_buf, k_cache[l][pos]);

        dispatch_gemv(kind, &w_v[l][0][0], x_norm, proj_buf, D_MODEL, D_MODEL);
        quantize(kind, proj_buf, v_cache[l][pos]);

        /* 3. Multi-Head Causal Attention with KV-Cache */
        /* The projection buffer is free until the attention output projection. */
        _Static_assert(N_HEADS == 4 && HEAD_DIM == 16 && D_MODEL == 64, "QK layout");
        _Static_assert(D_FF >= MAX_SEQ * N_HEADS, "QK scratch capacity");
        if (kind == BACKEND_VDOTACC)
            cie_attention_scores(q_vec, &k_cache[l][0][0], proj_buf, pos + 1);
        for (int h = 0; h < N_HEADS; h++) {
            const int8_t *qh = &q_vec[h * HEAD_DIM];
            int32_t scores[MAX_SEQ];
            int32_t max_s = -2147483647;
            for (int t = 0; t <= pos; t++) {
                const int8_t *kh = &k_cache[l][t][h * HEAD_DIM];
                int32_t dot = kind == BACKEND_VDOTACC
                    ? proj_buf[t * N_HEADS + h] : dispatch_dot16(kind, qh, kh);
                int32_t s = dot >> 5;
                scores[t] = s;
                if (s > max_s) max_s = s;
            }
            uint32_t weights[MAX_SEQ];
            uint32_t w_sum = 0;
            for (int t = 0; t <= pos; t++) {
                weights[t] = exp_approx_q8(scores[t] - max_s);
                w_sum += weights[t];
            }
            if (kind != BACKEND_SCALAR) {
                _Static_assert(MAX_SEQ <= 8, "attention weight sum bound");
                mix_head(&v_cache[l][0][h*HEAD_DIM], weights, pos+1,
                         ctx_vec+h*HEAD_DIM, w_sum);
                continue;
            }
            int64_t inv_sum = row_reciprocal(w_sum);
            for (int d = 0; d < HEAD_DIM; d++) {
                int32_t acc_v = 0;
                for (int t = 0; t <= pos; t++) {
                    acc_v += (int32_t)weights[t] * (int32_t)v_cache[l][t][h * HEAD_DIM + d];
                }
                ctx_vec[h * HEAD_DIM + d] = clamp_i8(row_quotient(acc_v, inv_sum));
            }
        }

        /* 4. Attention Output Projection W_o (64x64 GEMV) + Residual */
        dispatch_gemv(kind, &w_o[l][0][0], ctx_vec, proj_buf, D_MODEL, D_MODEL);
        add_residual(kind, proj_buf, x_res);

        /* 5. Pre-FFN RMSNorm */
        rmsnorm_quant_i8(kind, x_res, rms_ffn_w[l], x_norm);

        /* 6. SwiGLU / ReLU-Gated FFN: W_gate (128x64), W_up (128x64), W_down (64x128) */
        dispatch_gemv(kind, &w_gate[l][0][0], x_norm, proj_buf, D_FF, D_MODEL);
        dispatch_gemv(kind, &w_up[l][0][0],   x_norm, up_buf,   D_FF, D_MODEL);
        if (kind != BACKEND_SCALAR) {
            cie_gate128(proj_buf, up_buf, ffn_hid);
        } else {
            for (int i = 0; i < D_FF; i++) {
                int32_t g = proj_buf[i] >> 7;
                int32_t u = up_buf[i] >> 7;
                if (g < 0) g = 0;
                ffn_hid[i] = clamp_i8((g * u) >> 6);
            }
        }

        dispatch_gemv(kind, &w_down[l][0][0], ffn_hid, proj_buf, D_MODEL, D_FF);
        add_residual(kind, proj_buf, x_res);
    }

    /* 7. Final RMSNorm + LM Head Classifier (32x64 GEMV) + Greedy Argmax */
    rmsnorm_quant_i8(kind, x_res, rms_final_w, x_norm);
    dispatch_gemv(kind, &w_cls[0][0], x_norm, out_logits, VOCAB_SIZE, D_MODEL);

    int best_tok = 0;
    int32_t best_val = out_logits[0];
    for (int v = 1; v < VOCAB_SIZE; v++) {
        if (out_logits[v] > best_val) {
            best_val = out_logits[v];
            best_tok = v;
        }
    }
    return best_tok;
}

#ifdef MODEL_IMAGE
/* The four images differ only in the final byte of this selector. */
static volatile unsigned char selector[8] = "XSBENCH0";

int main(void) {
    xs_enable_vector();
    int backend = selector[7] - '0';
    if (backend < BACKEND_SCALAR || backend > BACKEND_VDOTACC) return 1;
    int tokens[GEN_STEPS], token = 5;
    int32_t logits[GEN_STEPS][VOCAB_SIZE] __attribute__((aligned(16)));
    printf("MODEL_BEGIN %d\n", backend);
    uint64_t c = read_mcycle(), i = read_minstret();
    for (int step = 0; step < GEN_STEPS; step++) {
        token = forward_llama_step((BackendKind)backend, token, step, logits[step]);
        tokens[step] = token;
    }
    c = read_mcycle() - c;
    i = read_minstret() - i;
    for (int step = 0; step < GEN_STEPS; step++) {
        if (tokens[step] != golden_tokens[step]) {
            printf("TOKEN_FAIL %d %d\n", step, tokens[step]);
            return 1;
        }
        for (int v = 0; v < VOCAB_SIZE; v++) {
            if (logits[step][v] != golden_logits[step][v]) {
                printf("LOGIT_FAIL %d %d %d %d\n", step, v, logits[step][v], golden_logits[step][v]);
                return 1;
            }
        }
    }
    printf("TOKENS %d %d %d %d\n", tokens[0], tokens[1], tokens[2], tokens[3]);
    printf("MODEL_PASS %d %d %d\n", backend, (int)c, (int)i);
    return 0;
}
#else
static void run_autoregressive_generation(
    BackendKind kind, int prompt_tok,
    int out_tokens[GEN_STEPS], int32_t logits[GEN_STEPS][VOCAB_SIZE],
    uint64_t *elapsed_cycles, uint64_t *elapsed_instret
) {
    /* Each step writes K and V at pos before reading the prefix 0..pos. */
    uint64_t c0 = read_mcycle();
    uint64_t i0 = read_minstret();

    int cur_tok = prompt_tok;
    for (int step = 0; step < GEN_STEPS; step++) {
        cur_tok = forward_llama_step(kind, cur_tok, step, logits[step]);
        out_tokens[step] = cur_tok;
    }

    *elapsed_cycles  = read_mcycle() - c0;
    *elapsed_instret = read_minstret() - i0;
}

int main(void) {
    xs_enable_vector();
    init_model_weights();

    printf("===== CIE2026 2-Layer INT8 Llama Mini-LLM Inference Benchmark =====\n");
    printf("MODEL_CONFIG: layers=%d d_model=%d heads=%d d_ff=%d vocab=%d gen_tokens=%d\n",
           N_LAYERS, D_MODEL, N_HEADS, D_FF, VOCAB_SIZE, GEN_STEPS);

    int tok_ref[GEN_STEPS], tok_rvv[GEN_STEPS], tok_vdot[GEN_STEPS], tok_vdotacc[GEN_STEPS];
    static int32_t log_ref[GEN_STEPS][VOCAB_SIZE], log_rvv[GEN_STEPS][VOCAB_SIZE];
    static int32_t log_vdot[GEN_STEPS][VOCAB_SIZE], log_vdotacc[GEN_STEPS][VOCAB_SIZE];
    uint64_t cyc_ref = 0, ins_ref = 0;
    uint64_t cyc_rvv = 0, ins_rvv = 0;
    uint64_t cyc_vdot = 0, ins_vdot = 0;
    uint64_t cyc_vdotacc = 0, ins_vdotacc = 0;

    const int PROMPT_TOKEN = 5;

    /* Serial correctness run. Use parallel.sh for cold-start comparisons. */
    run_autoregressive_generation(BACKEND_SCALAR,  PROMPT_TOKEN, tok_ref,     log_ref,     &cyc_ref,     &ins_ref);
    run_autoregressive_generation(BACKEND_RVV,     PROMPT_TOKEN, tok_rvv,     log_rvv,     &cyc_rvv,     &ins_rvv);
    run_autoregressive_generation(BACKEND_VDOT,    PROMPT_TOKEN, tok_vdot,    log_vdot,    &cyc_vdot,    &ins_vdot);
    run_autoregressive_generation(BACKEND_VDOTACC, PROMPT_TOKEN, tok_vdotacc, log_vdotacc, &cyc_vdotacc, &ins_vdotacc);

    int logit_mismatch = 0;
    int token_mismatch = 0;
    for (int s = 0; s < GEN_STEPS; s++) {
        if (tok_rvv[s] != tok_ref[s] || tok_vdot[s] != tok_ref[s] || tok_vdotacc[s] != tok_ref[s]) {
            token_mismatch++;
        }
        for (int v = 0; v < VOCAB_SIZE; v++) {
            if (log_rvv[s][v] != log_ref[s][v] || log_vdot[s][v] != log_ref[s][v] ||
                log_vdotacc[s][v] != log_ref[s][v]) logit_mismatch++;
        }
    }

    printf("GENERATED_TOKENS_GOLDEN=[%d, %d, %d, %d]\n",
           tok_ref[0], tok_ref[1], tok_ref[2], tok_ref[3]);
    printf("GENERATED_TOKENS_VDOTACC=[%d, %d, %d, %d]\n",
           tok_vdotacc[0], tok_vdotacc[1], tok_vdotacc[2], tok_vdotacc[3]);

    printf("LLM_SCALAR_CYCLES=%d\n",   (int)cyc_ref);
    printf("LLM_SCALAR_INSTRET=%d\n",  (int)ins_ref);
    printf("LLM_RVV_CYCLES=%d\n",      (int)cyc_rvv);
    printf("LLM_RVV_INSTRET=%d\n",     (int)ins_rvv);
    printf("LLM_VDOT_CYCLES=%d\n",     (int)cyc_vdot);
    printf("LLM_VDOT_INSTRET=%d\n",    (int)ins_vdot);
    printf("LLM_VDOTACC_CYCLES=%d\n",  (int)cyc_vdotacc);
    printf("LLM_VDOTACC_INSTRET=%d\n", (int)ins_vdotacc);

    printf("LLM_TOKEN_MISMATCH=%d\n", token_mismatch);
    printf("LLM_LOGIT_MISMATCH=%d\n", logit_mismatch);

    if (token_mismatch == 0 && logit_mismatch == 0) {
        printf("TINY_LLM_ALL_PASS\n");
        return 0;
    }
    printf("TINY_LLM_FAIL\n");
    return 1;
}

#endif
