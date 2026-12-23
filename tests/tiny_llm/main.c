#include <stdint.h>
#include <stddef.h>
#include <klib.h>
#include "projection.h"
#include "scores.h"
#include "fixed_point.h"
#include "isqrt.h"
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
 *   - Total dot8 operations per 4-token generation: 41,104 dot8 equivalents (40,960 projection + 144 QK)
 *
 * Compares 4 End-to-End Execution Backends (asserting 100% bit-exact logits & tokens):
 *   0. Scalar C Golden Reference
 *   1. Standard RVV 1.0 (two rows, 64 products per widening reduction)
 *   2. Custom vdot.vv (two rows, balanced reduction of partials)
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
static int8_t k_cache[N_LAYERS][MAX_SEQ][D_MODEL]    __attribute__((aligned(64)));
static int8_t v_cache[N_LAYERS][MAX_SEQ][D_MODEL]    __attribute__((aligned(64)));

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

#if defined(SCALAR_TILE) && SCALAR_TILE > 0
#include "scalar_tile.h"
#endif
#include "rvv_tiled.h"
#include "dot_tiled.h"
#include "rvv_wide.h"
#include "dot_tree.h"

static inline void dispatch_gemv(
    BackendKind kind, const int8_t *W, const int8_t *x, int32_t *y, size_t M, size_t K
) {
    switch (kind) {
        case BACKEND_SCALAR:
#if defined(SCALAR_TILE) && SCALAR_TILE > 0
            if (M % SCALAR_TILE == 0 && K % 4 == 0) {
                gemv_scalar_tile(W, x, y, M, K);
                break;
            }
#endif
            gemv_scalar(W, x, y, M, K);
            break;
        case BACKEND_RVV:
            if (M && M%2 == 0 && K == 64) cie_rvv64(W,x,y,M);
            else if (M && M%2 == 0 && K == 128) cie_rvv128(W,x,y,M);
            else gemv_rvv_tiled(W,x,y,M,K);
            break;
        case BACKEND_VDOT:
            if (M && M%2 == 0 && K == 64) cie_tree64(W,x,y,M);
            else if (M && M%2 == 0 && K == 128) cie_tree128(W,x,y,M);
            else gemv_vdot_only(W,x,y,M,K);
            break;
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
    uint64_t sum_sq;
    if (kind == BACKEND_SCALAR) {
        sum_sq = scalar_sum_sq(x);
    } else {
#if defined(RMS_SUM_PAIR) && RMS_SUM_PAIR
        sum_sq = cie_sum_pair64(x);
#else
        sum_sq = cie_sum_sq64(x);
#endif
    }
    uint32_t mean_sq = (sum_sq >> 6) + 1u;
    uint32_t rms = isqrt_u32(mean_sq);
    if (kind != BACKEND_SCALAR) {
        int shift = scale_shift(rms);
        cie_scale64_raw(x, weight, out, scale_multiplier(rms, shift), shift);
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

/* A single positive attention weight cancels in the weighted mean.
 * At position zero V is already the context. Keep both K and V cached
 * for later positions, skipping only the unused Q projection and scores. */
static const int8_t *attention_context(BackendKind kind, int l, int pos,
                                       const int8_t *x_norm, int32_t *proj_buf,
                                       int8_t *ctx_vec) {
    if (pos == 0) return v_cache[l][0];
    int8_t q_vec[D_MODEL] __attribute__((aligned(64)));
#if defined(USE_VDOT16) && USE_VDOT16
    if (kind == BACKEND_VDOTACC) {
        cie_project64_quant_v16_raw(&w_q[l][0][0], x_norm, q_vec, D_MODEL);
    } else
#endif
    {
        dispatch_gemv(kind, &w_q[l][0][0], x_norm, proj_buf, D_MODEL, D_MODEL);
        quantize(kind, proj_buf, q_vec);
    }

    /* 3. Multi-Head Causal Attention with KV-Cache */
    /* The projection buffer is free until the attention output projection. */
    _Static_assert(N_HEADS == 4 && HEAD_DIM == 16 && D_MODEL == 64, "QK layout");
    _Static_assert(D_FF >= MAX_SEQ * N_HEADS, "QK scratch capacity");
    int batched = kind == BACKEND_VDOTACC;
    if (batched) {
#if defined(USE_VDOT16) && USE_VDOT16
        cie_attention_scores_v16(q_vec, &k_cache[l][0][0], proj_buf, pos + 1);
#else
        cie_attention_scores(q_vec, &k_cache[l][0][0], proj_buf, pos + 1);
#endif
    }
#if defined(RVV_QK) && RVV_QK
    if (kind == BACKEND_RVV) {
        cie_rvv_attention_scores(q_vec, &k_cache[l][0][0], proj_buf, pos + 1);
        batched = 1;
    }
#endif
    int32_t max_score[N_HEADS] = {INT32_MIN, INT32_MIN, INT32_MIN, INT32_MIN};
    for (int t = 0; t <= pos; ++t) {
        for (int h = 0; h < N_HEADS; ++h) {
            int i = t * N_HEADS + h;
            int32_t score = batched ? proj_buf[i] :
                dispatch_dot16(kind, q_vec + h * HEAD_DIM, &k_cache[l][t][h * HEAD_DIM]);
            proj_buf[i] = score >> 5;
            if (proj_buf[i] > max_score[h]) max_score[h] = proj_buf[i];
        }
    }
    uint32_t flat_weights[MAX_SEQ * N_HEADS] __attribute__((aligned(64)));
    uint32_t totals[N_HEADS] = {0};
    for (int t = 0; t <= pos; ++t) {
        for (int h = 0; h < N_HEADS; ++h) {
            int i = t * N_HEADS + h;
            flat_weights[i] = exp_approx_q8(proj_buf[i] - max_score[h]);
            totals[h] += flat_weights[i];
        }
    }
    int32_t head_multipliers[N_HEADS];
    for (int h = 0; h < N_HEADS; ++h) {
        head_multipliers[h] = scale_multiplier(totals[h], 38);
        if (kind != BACKEND_SCALAR) continue;
        int64_t inv_sum = head_multipliers[h];
        for (int d = 0; d < HEAD_DIM; d++) {
            int32_t acc_v = 0;
            for (int t = 0; t <= pos; t++) {
                acc_v += (int32_t)flat_weights[t * N_HEADS + h] *
                         (int32_t)v_cache[l][t][h * HEAD_DIM + d];
            }
            ctx_vec[h * HEAD_DIM + d] = clamp_i8(row_quotient(acc_v, inv_sum));
        }
    }
    if (kind != BACKEND_SCALAR) {
        _Static_assert(MAX_SEQ <= 8, "attention weight sum bound");
        cie_mix64(&v_cache[l][0][0], flat_weights, pos + 1, ctx_vec,
                  head_multipliers);
    }
    return ctx_vec;
}

/* Single autoregressive Transformer forward step at sequence position `pos` */
static int forward_llama_step(
    BackendKind kind, int token_id, int pos, int32_t *out_logits
) {
    unsigned long saved_vcsr;
    /* Raw VDOT16 FFN entry points assume the caller-selected RDN mode. */
    __asm__ volatile ("csrrwi %0, vcsr, 4" : "=r"(saved_vcsr) :: "memory");
    int16_t x_res[D_MODEL]       __attribute__((aligned(64)));
    int8_t  x_norm[D_MODEL]      __attribute__((aligned(64)));
    int32_t proj_buf[D_FF]       __attribute__((aligned(64)));
    int32_t up_buf[D_FF]         __attribute__((aligned(64)));
    int8_t  ctx_vec[D_MODEL]     __attribute__((aligned(64)));
    int8_t  ffn_hid[D_FF]        __attribute__((aligned(64)));

    if (kind != BACKEND_SCALAR) {
        cie_emb_add64(tok_emb[token_id], pos_emb[pos], x_res);
    } else {
        for (int i = 0; i < D_MODEL; i++) {
            x_res[i] = (int16_t)tok_emb[token_id][i] + (int16_t)pos_emb[pos][i];
        }
    }

    for (int l = 0; l < N_LAYERS; l++) {
        /* 1. Pre-Attention RMSNorm */
        rmsnorm_quant_i8(kind, x_res, rms_att_w[l], x_norm);

        /* 2. Populate the KV cache before reading the causal prefix. */
#if defined(USE_VDOT16) && USE_VDOT16
        if (kind == BACKEND_VDOTACC) {
            cie_project64_quant_v16_raw(&w_k[l][0][0], x_norm, k_cache[l][pos], D_MODEL);
            cie_project64_quant_v16_raw(&w_v[l][0][0], x_norm, v_cache[l][pos], D_MODEL);
        } else
#endif
        {
            dispatch_gemv(kind, &w_k[l][0][0], x_norm, proj_buf, D_MODEL, D_MODEL);
            quantize(kind, proj_buf, k_cache[l][pos]);

            dispatch_gemv(kind, &w_v[l][0][0], x_norm, proj_buf, D_MODEL, D_MODEL);
            quantize(kind, proj_buf, v_cache[l][pos]);
        }

        const int8_t *context = attention_context(kind, l, pos, x_norm, proj_buf, ctx_vec);

        /* 4. Attention Output Projection W_o (64x64 GEMV) + Residual */
#if defined(USE_VDOT16) && USE_VDOT16
        if (kind == BACKEND_VDOTACC) {
            cie_project64_res_v16_raw(&w_o[l][0][0], context, x_res, D_MODEL);
        } else
#endif
        {
            dispatch_gemv(kind, &w_o[l][0][0], context, proj_buf, D_MODEL, D_MODEL);
            add_residual(kind, proj_buf, x_res);
        }

        /* 5. Pre-FFN RMSNorm */
        rmsnorm_quant_i8(kind, x_res, rms_ffn_w[l], x_norm);

        /* 6. SwiGLU / ReLU-Gated FFN: W_gate (128x64), W_up (128x64), W_down (64x128) */
#if defined(USE_VDOT16) && USE_VDOT16
        if (kind == BACKEND_VDOTACC) {
            cie_ffn_gate_up_v16_raw(&w_gate[l][0][0], &w_up[l][0][0], x_norm, ffn_hid, D_FF);
            cie_reuse128_res_v16_raw(&w_down[l][0][0], ffn_hid, x_res, D_MODEL);
        } else
#endif
        {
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
    __asm__ volatile ("csrw vcsr, %0" :: "r"(saved_vcsr) : "memory");
    return best_tok;
}

#ifdef MODEL_PROMPTS
#include "prompts.inc"
#elif defined(MODEL_IMAGE)
/* The four images differ only in the final byte of this selector. */
static volatile unsigned char selector[8] = "XSBENCH0";

int main(void) {
    xs_enable_vector();
    int backend = selector[7] - '0';
    if (backend < BACKEND_SCALAR || backend > BACKEND_VDOTACC) return 1;
    int tokens[GEN_STEPS], token = 5;
    int32_t logits[GEN_STEPS][VOCAB_SIZE] __attribute__((aligned(64)));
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
