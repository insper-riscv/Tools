// Escreve um padrão conhecido, com bytes distintos, num endereço fixo, para
// tests/test_generate_golden.py conferir que o generate_golden lê de volta os
// bytes certos na ordem certa.
#include <stdint.h>

// Endereço fixo da RAM que o teste lê: ponteiro para endereço fixo pede macro.
#define RV32_PASS_BUFFER ((volatile uint32_t*)0x80000100U)

// Grava o padrão no endereço fixo.
int main(void) {
    RV32_PASS_BUFFER[0] = 0xAABBCCDD;
    return 0;
}
