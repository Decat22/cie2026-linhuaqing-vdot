#include "../gemv/schedule.inc"

/* a0=W, a1=x, a2=y, a3=positive row count divisible by eight.
 * Caller enables VS. Keep the activation resident across all row blocks.
 */
    .globl cie_project64
    .type cie_project64,@function
cie_project64:
    PRELOAD64
.Lrows:
    ROWS4 24,0
    ROWS4 28,0
    OUTPUT8 0
    addi a3,a3,-8
    bnez a3,.Lrows
    ret
    .size cie_project64,.-cie_project64
