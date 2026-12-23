#ifndef TINY_LLM_PROJECTION_H
#define TINY_LLM_PROJECTION_H

#include "../../sw/include/xs_vdot.h"

/* Inputs are row-major. All model shapes have M % 4 == 0 and K % 16 == 0. */
extern void cie_project64_v16(const int8_t *, const int8_t *, int32_t *, size_t);
extern void cie_project64_quant_v16(const int8_t *, const int8_t *, int8_t *, size_t);
extern void cie_project64_quant_v16_raw(const int8_t *, const int8_t *, int8_t *, size_t);
extern void cie_project64_res_v16(const int8_t *, const int8_t *, int16_t *, size_t);
extern void cie_project64_res_v16_raw(const int8_t *, const int8_t *, int16_t *, size_t);
extern void cie_reuse128_v16(const int8_t *, const int8_t *, int32_t *, size_t);
extern void cie_reuse128_res_v16(const int8_t *, const int8_t *, int16_t *, size_t);
extern void cie_reuse128_res_v16_raw(const int8_t *, const int8_t *, int16_t *, size_t);
extern void cie_ffn_gate_up_v16(const int8_t *, const int8_t *, const int8_t *, int8_t *, size_t);
extern void cie_ffn_gate_up_v16_raw(const int8_t *, const int8_t *, const int8_t *, int8_t *, size_t);

extern void cie_project64(const int8_t *, const int8_t *, int32_t *, size_t);

extern void cie_reuse128(const int8_t *, const int8_t *, int32_t *, size_t);

extern void cie_project128(const int8_t *, const int8_t *, int32_t *, size_t);

static inline void gemv_projection(const int8_t *w, const int8_t *x, int32_t *y,
                                   size_t rows, size_t cols) {
#if defined(USE_VDOT16) && USE_VDOT16
    if (cols == 64 && rows && rows % 8 == 0)
        cie_project64_v16(w, x, y, rows);
    else if (cols == 128 && rows && rows % 8 == 0)
        cie_reuse128_v16(w, x, y, rows);
    else
        xs_gemv_i8_vdotacc(w, x, y, rows, cols);
#else
    if (cols == 64 && rows && rows % 8 == 0)
        cie_project64(w, x, y, rows);
    else if (cols == 128 && rows && rows % 16 == 0)
        cie_reuse128(w, x, y, rows);
    else if (cols == 128 && rows && rows % 8 == 0)
        cie_project128(w, x, y, rows);
    else
        xs_gemv_i8_vdotacc(w, x, y, rows, cols);
#endif
}
#endif
