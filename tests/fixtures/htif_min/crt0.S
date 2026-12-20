/* Partida mínima dos programas de fixture HTIF. Não é o crt0.S real do
 * projeto que usa o Tools, só o bastante para chamar main() e sinalizar o
 * fim por HTIF ao tests/test_generate_golden.py. */
.section .text.start
.global _start
_start:
    la sp, _stack_top
    call main

    /* HTIF: 1 = passou. Aqui não há protocolo de reinício, que é assunto
     * do projeto real. Esta fixture só precisa provar que o
     * generate_golden acha tohost, espera por ele e lê a memória de volta
     * corretamente. */
    li   t0, 1
    la   t1, tohost
    sw   t0, 0(t1)
1:
    j 1b
