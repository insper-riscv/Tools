// O que o crt0 hospedado da toolchain pede: o exit() termina no _exit(). O
// código 0 é PASS (tohost 1), qualquer outro é FAIL (tohost (code << 1) | 1),
// e depois a rv32_wait_restart da memória de boot assume.
#include <stddef.h>
#include <stdint.h>

// Endereço do tohost, no topo da RAM: ponteiro para endereço fixo pede macro.
#define RV32_TOHOST ((volatile uint32_t*)0x0002FFF0U)

// Publica o resultado e salta para a rotina de espera da memória de boot.
[[noreturn]] void _exit(int code) {
    RV32_TOHOST[0] = code == 0 ? 1U : ((uint32_t)code << 1) | 1U;
    RV32_TOHOST[1] = 0U;
    // O nome da rotina é fixado pelo gerador e não é um nome de função aceito
    // em C; o salto sem retorno é uma instrução, como no platform.h gerado.
    __asm__ volatile("tail rv32_wait_restart");
    unreachable();
}
