    .text
    .globl _start
_start:
    csrr a0,vlenb
    li t0,16
    bne a0,t0,1f
    call main
1:  li a7,93
    ecall
