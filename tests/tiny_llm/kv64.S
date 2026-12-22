#include "../gemv/schedule.inc"

/* Compute two 64x64 projections over the same activation. Arguments are
 * (wk, wv, x, yk, yv, rows), with rows positive and divisible by eight.
 * Keep x in v0..v7 while both row-major weight matrices stream through.
 */
    .globl cie_project_kv64
    .type cie_project_kv64,@function
cie_project_kv64:
    mv t0,a1
    mv t1,a5
    mv t2,a4
    mv a1,a2
    mv a2,a3
    mv a3,a5
    PRELOAD64
.Lkv_k:
    ROWS4 24,0
    ROWS4 28,0
    OUTPUT8 0
    addi a3,a3,-8
    bnez a3,.Lkv_k
    mv a0,t0
    mv a2,t2
    mv a3,t1
    addi a5,a0,64
    addi a6,a0,128
    addi a7,a0,192
.Lkv_v:
    ROWS4 24,0
    ROWS4 28,0
    OUTPUT8 0
    addi a3,a3,-8
    bnez a3,.Lkv_v
    ret
    .size cie_project_kv64,.-cie_project_kv64
