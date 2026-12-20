// Programa do teste dos arquivos do FreeRTOS: confere os dados, o bss, o TLS, a
// pilha, o heap e as operações atômicas, e devolve um código por falha.
#include <stdatomic.h>
#include <stdint.h>

// Início do heap, publicado por symbols.S.
extern const char* const kHeapStart;
// Fim do heap, publicado por symbols.S.
extern const char* const kHeapEnd;
// Topo da pilha, publicado por symbols.S.
extern const char* const kStackTop;
// Fundo da pilha, publicado por symbols.S.
extern const char* const kStackBottom;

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

// Variável por thread com valor inicial (.tdata).
thread_local int32_t tl = 7;
// Variável por thread sem valor inicial (.tbss).
thread_local int32_t tz;
// Contador atômico de 32 bits.
static _Atomic uint32_t counter;
// Sinalizador atômico de 8 bits.
static _Atomic uint8_t flag;
// Valor atômico de 64 bits.
static _Atomic uint64_t big;
// Variável global com valor inicial (.data).
int32_t initialised = 5;
// Variável global sem valor inicial (.bss).
int32_t zeroed;

// Executa as conferências e devolve 0 quando todas passam.
int main(void) {
    char local;
    uint32_t expected = 3U;
    atomic_fetch_add(&counter, 3U);
    atomic_fetch_or(&flag, 1U);
    atomic_fetch_xor(&big, 5U);
    if (!atomic_compare_exchange_strong(&counter, &expected, 9U)) {
        return 1;
    }
    if (atomic_load(&counter) != 9U || atomic_load(&flag) != 1U ||
        atomic_load(&big) != 5U) {
        return 2;
    }
    if (tl != 7 || tz != 0) {
        return 3;
    }
    if (initialised != 5 || zeroed != 0) {
        return 4;
    }
    if (&local >= kStackTop || &local < kStackBottom) {
        return 5;
    }
    return kHeapEnd > kHeapStart ? 0 : 6;
}
