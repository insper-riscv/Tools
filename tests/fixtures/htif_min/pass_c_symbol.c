// Escreve um padrão conhecido numa variável global, para
// tests/test_generate_golden.py conferir que o golden_generator.symbol_range
// obtém do ELF o endereço e o tamanho dela, sem --start/--end à mão.
#include <stdint.h>

// Resultado que o teste localiza pelo nome no ELF.
volatile uint32_t results[2];

// Grava o padrão nas duas palavras.
int main(void) {
    results[0] = 0xAABBCCDD;
    results[1] = 0x11223344;
    return 0;
}
