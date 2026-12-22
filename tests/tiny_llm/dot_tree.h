#ifndef TINY_DOT_TREE_H
#define TINY_DOT_TREE_H
#include <stdint.h>
#include <stddef.h>
/* Positive even row count. VS enabled by the caller. */
void cie_tree64(const int8_t *, const int8_t *, int32_t *, size_t);
void cie_tree128(const int8_t *, const int8_t *, int32_t *, size_t);
#endif
