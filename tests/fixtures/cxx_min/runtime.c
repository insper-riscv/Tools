// O que um programa C++ precisa da plataforma: o exit() termina no _exit(), que
// leva o código a `tohost`, onde o HTIF do Spike o lê; e os fluxos padrão, que
// o `std::terminate` da libstdc++ referencia (o runtime real de uma plataforma
// os define no seu stdio.c). A saída é descartada.
#include <stdint.h>
#include <stdio.h>

// Palavra de 64 bits em que o HTIF recebe o código de saída.
alignas(64) volatile uint32_t tohost[2];
// Palavra de 64 bits em que o host responde ao programa.
alignas(64) volatile uint32_t fromhost[2];

// Publica o código de saída no formato do HTIF e espera o host encerrar.
[[noreturn]] void _exit(int code) {
    tohost[1] = 0U;
    tohost[0] = ((uint32_t)code << 1) | 1U;
    for (;;) {
    }
}

// Descarta o caractere escrito e o devolve como sucesso.
static int Discard(char c, [[maybe_unused]] FILE* stream) {
    return (unsigned char)c;
}

// Fluxo sem destino, usado como saída padrão e de erro.
static FILE sink =
    FDEV_SETUP_STREAM(Discard, nullptr, nullptr, _FDEV_SETUP_WRITE);
// Saída padrão que a picolibc espera da plataforma.
FILE* const stdout = &sink;
// Saída de erro que a picolibc espera da plataforma.
FILE* const stderr = &sink;
