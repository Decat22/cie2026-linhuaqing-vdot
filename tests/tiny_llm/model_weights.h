#ifndef TINY_MODEL_WEIGHTS_H
#define TINY_MODEL_WEIGHTS_H

#include <stdint.h>
#include <stddef.h>

#define N_LAYERS   2
#define D_MODEL    64
#define N_HEADS    4
#define HEAD_DIM   16
#define D_FF       128
#define VOCAB_SIZE 32
#define MAX_SEQ    8
#define GEN_STEPS  4

#ifdef MODEL_IMAGE
#include "model_data.inc"
#else
/* Model weights are 64-byte aligned for the panel and whole-register loads. */
static int8_t tok_emb[VOCAB_SIZE][D_MODEL]           __attribute__((aligned(64)));
static int8_t pos_emb[MAX_SEQ][D_MODEL]              __attribute__((aligned(64)));
static int8_t rms_att_w[N_LAYERS][D_MODEL]           __attribute__((aligned(64)));
static int8_t w_q[N_LAYERS][D_MODEL][D_MODEL]        __attribute__((aligned(64)));
static int8_t w_k[N_LAYERS][D_MODEL][D_MODEL]        __attribute__((aligned(64)));
static int8_t w_v[N_LAYERS][D_MODEL][D_MODEL]        __attribute__((aligned(64)));
static int8_t w_o[N_LAYERS][D_MODEL][D_MODEL]        __attribute__((aligned(64)));
static int8_t rms_ffn_w[N_LAYERS][D_MODEL]           __attribute__((aligned(64)));
static int8_t w_gate[N_LAYERS][D_FF][D_MODEL]        __attribute__((aligned(64)));
static int8_t w_up[N_LAYERS][D_FF][D_MODEL]          __attribute__((aligned(64)));
static int8_t w_down[N_LAYERS][D_MODEL][D_FF]        __attribute__((aligned(64)));
static int8_t rms_final_w[D_MODEL]                   __attribute__((aligned(64)));
static int8_t w_cls[VOCAB_SIZE][D_MODEL]             __attribute__((aligned(64)));

/* Deterministic structured weight initialization */
static uint32_t lcg_next(uint32_t *st) {
    *st = (*st) * 1664525u + 1013904223u;
    return *st;
}

static void fill_i8(int8_t *buf, size_t n, uint32_t *st, int shift) {
    for (size_t i = 0; i < n; i++) {
        int32_t r = (int8_t)(lcg_next(st) >> 24);
        buf[i] = (int8_t)(r >> shift);
    }
}

static void init_model_weights(void) {
    uint32_t st = 0x20261219u;
    fill_i8(&tok_emb[0][0],   sizeof(tok_emb),   &st, 1);
    fill_i8(&pos_emb[0][0],   sizeof(pos_emb),   &st, 2);
    for (int l = 0; l < N_LAYERS; l++) {
        for (int i = 0; i < D_MODEL; i++) {
            rms_att_w[l][i] = (int8_t)(64 + ((int)(lcg_next(&st) >> 27) & 31));
            rms_ffn_w[l][i] = (int8_t)(64 + ((int)(lcg_next(&st) >> 27) & 31));
        }
        fill_i8(&w_q[l][0][0],    D_MODEL * D_MODEL, &st, 1);
        fill_i8(&w_k[l][0][0],    D_MODEL * D_MODEL, &st, 1);
        fill_i8(&w_v[l][0][0],    D_MODEL * D_MODEL, &st, 1);
        fill_i8(&w_o[l][0][0],    D_MODEL * D_MODEL, &st, 1);
        fill_i8(&w_gate[l][0][0], D_FF * D_MODEL,    &st, 1);
        fill_i8(&w_up[l][0][0],   D_FF * D_MODEL,    &st, 1);
        fill_i8(&w_down[l][0][0], D_MODEL * D_FF,    &st, 1);
    }
    for (int i = 0; i < D_MODEL; i++) {
        rms_final_w[i] = (int8_t)(64 + ((int)(lcg_next(&st) >> 27) & 31));
    }
    fill_i8(&w_cls[0][0], sizeof(w_cls), &st, 1);
}

#endif
#endif
