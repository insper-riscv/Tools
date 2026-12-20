// Escreve num endereço fixo um padrão conhecido, com bytes distinguíveis.
// É o par em assembly do pass_c.c, para que o
// tests/test_generate_golden.py exercite o generate_golden com um teste C
// compilado e com um teste asm escrito à mão, como os tests/c/real/*.c e
// *.S do projeto que usa o Tools.
.section .text
.globl main
main:
    li   t0, 0x80000100
    li   t1, 0x11223344
    sw   t1, 0(t0)
    ret
