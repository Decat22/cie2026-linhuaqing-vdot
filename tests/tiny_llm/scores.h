#ifndef CIE_SCORES_H
#define CIE_SCORES_H
#include <stddef.h>
#include <stdint.h>

/* Raw QK products in [time][head] order. Each query and key has four
 * consecutive 16-byte heads. The caller enables VS and limits count
 * to the initialized prefix of the key cache. */
void cie_attention_scores_v16(const int8_t *q, const int8_t *keys,
                              int32_t *scores, size_t count);
void cie_attention_scores(const int8_t *q, const int8_t *keys,
                          int32_t *scores, size_t count);
void cie_rvv_attention_scores(const int8_t *q, const int8_t *keys,
                              int32_t *scores, size_t count);
#endif
