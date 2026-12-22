#ifndef CIE_POST_H
#define CIE_POST_H
#include <stdint.h>

/* Fixed Tiny-LLM dimensions. Caller enables VS. */
void cie_quant64(const int32_t *input, int8_t *output);
void cie_gate128(const int32_t *gate, const int32_t *up, int8_t *output);
void cie_residual64(const int32_t *input, int16_t *residual);
uint64_t cie_sum_sq64(const int16_t *input);
uint64_t cie_sum_pair64(const int16_t *input);
void cie_emb_add64(const int8_t *tok, const int8_t *pos, int16_t *out);
#endif
