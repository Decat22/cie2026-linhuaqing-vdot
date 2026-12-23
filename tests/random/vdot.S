    .text
    .balign 4
    .globl cie_random_dots
    .type cie_random_dots, @function
/* a0/a1: 16 source bytes, a2: old vd, a3: four full VLEN results.
 * Reload the poisoned old destination before every operation. */
cie_random_dots:
    vsetivli zero, 16, e8, m1, ta, ma
    vle8.v v8, (a0)
    vle8.v v9, (a1)
    .irp funct7, 0x01, 0x03, 0x05, 0x07
    vl1re32.v v10, (a2)
    .word (\funct7 << 25) | (9 << 20) | (8 << 15) | (10 << 7) | 0x0b
    vs1r.v v10, (a3)
    addi a3, a3, 16
    .endr
    ret
    .size cie_random_dots, .-cie_random_dots
