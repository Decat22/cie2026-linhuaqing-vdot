#ifndef TINY_RVV_WIDE_H
#define TINY_RVV_WIDE_H
#include <stdint.h>
#include <stddef.h>
/* Positive even row count. VS enabled by the caller. */
void cie_rvv64(const int8_t *, const int8_t *, int32_t *, size_t);
void cie_rvv128(const int8_t *, const int8_t *, int32_t *, size_t);
#endif
