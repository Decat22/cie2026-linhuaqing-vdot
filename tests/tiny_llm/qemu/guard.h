/* Linux/riscv user-mode QEMU with 4 KiB pages. */
#ifndef CIE_QEMU_GUARD_H
#define CIE_QEMU_GUARD_H

#include <stdint.h>
enum { PAGE = 4096 };

static long protect(int8_t *page) {
    register long a0 __asm__("a0") = (long)page;
    register long a1 __asm__("a1") = PAGE;
    register long a2 __asm__("a2") = 0;   /* PROT_NONE */
    register long a7 __asm__("a7") = 226; /* Linux/riscv mprotect */
    __asm__ volatile("ecall" : "+r"(a0) : "r"(a1), "r"(a2), "r"(a7) : "memory");
    return a0;
}

#endif
