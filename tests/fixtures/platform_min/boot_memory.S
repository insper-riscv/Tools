/* Memória de boot reduzida para o runtime picolibc. Limpa as quatro
 * palavras HTIF (tohost e fromhost, de 64 bits cada, no topo da RAM) e
 * salta para INSTR_BASE, onde está o crt0 (_start) da toolchain. */
    .section .text.reset
    .global _reset
_reset:
    li   t0, 0x00030000
    sw   x0, -16(t0)             // tohost low    = 0x0002FFF0
    sw   x0, -12(t0)             // tohost high   = 0x0002FFF4
    sw   x0, -8(t0)              // fromhost low  = 0x0002FFF8
    sw   x0, -4(t0)              // fromhost high = 0x0002FFFC
    li   t0, 0x00000800          // INSTR_BASE: o _start do crt0
    jr   t0

    /* Onde todo teste termina (RV32_PASS/RV32_FAIL, _exit). O teste já
     * escreveu tohost, então espera o hospedeiro escrever fromhost e
     * recomeça. Fixo em 0x100 pelo boot_memory.ld e, na imagem de um teste,
     * por `--defsym=rv32_wait_restart=0x100` no arquivo de specs. */
    .section .text.wait_restart
    .global rv32_wait_restart
rv32_wait_restart:
    li   t0, 0x00030000
rv32_wait_restart_poll:
    lw   t1, -8(t0)
    beqz t1, rv32_wait_restart_poll
    j    _reset
