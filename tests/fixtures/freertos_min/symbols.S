// Endereços que o script de link gerado define com nomes reservados (__heap_start
// e semelhantes), publicados como constantes que o C do teste lê por nomes que o
// guia de C aceita.
    .section .rodata
    .balign 4

    .global kHeapStart
kHeapStart:
    .word __heap_start

    .global kHeapEnd
kHeapEnd:
    .word __heap_end

    .global kStackTop
kStackTop:
    .word __stack_top

    .global kStackBottom
kStackBottom:
    .word __stack_bottom
