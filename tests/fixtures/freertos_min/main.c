#include <stdatomic.h>
#include <stdint.h>

extern char __heap_start[], __heap_end[], __stack_top[], __stack_bottom[];

volatile unsigned int tohost[2] __attribute__((aligned(64)));
volatile unsigned int fromhost[2] __attribute__((aligned(64)));

void _exit(int code)
{
    tohost[1] = 0u;
    tohost[0] = ((unsigned int)code << 1) | 1u;
    for (;;) {
    }
}

_Thread_local int tl = 7;
_Thread_local int tz;
static _Atomic uint32_t counter;
static _Atomic uint8_t flag;
static _Atomic uint64_t big;
int initialised = 5;
int zeroed;

int main(void)
{
    char local;
    uint32_t expected = 3u;
    atomic_fetch_add(&counter, 3u);
    atomic_fetch_or(&flag, 1u);
    atomic_fetch_xor(&big, 5u);
    if (!atomic_compare_exchange_strong(&counter, &expected, 9u)) {
        return 1;
    }
    if (atomic_load(&counter) != 9u || atomic_load(&flag) != 1u ||
        atomic_load(&big) != 5u) {
        return 2;
    }
    if (tl != 7 || tz != 0) {
        return 3;
    }
    if (initialised != 5 || zeroed != 0) {
        return 4;
    }
    if (&local >= __stack_top || &local < __stack_bottom) {
        return 5;
    }
    return __heap_end > __heap_start ? 0 : 6;
}
