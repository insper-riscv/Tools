/* Linker script mínimo e independente dos programas de fixture HTIF do
 * tests/test_generate_golden.py. NÃO é o link.ld/crt0.S real do projeto
 * que usa o Tools, só o bastante para provar que a orquestração do Spike
 * no golden_generator.generate_golden funciona de ponta a ponta.
 * 0x80000000 é a base de DRAM padrão do Spike. O test_generate_golden.py
 * ainda a passa em mem_regions (o generate_golden sempre a exige, ver a
 * docstring dele), mas usar o mesmo endereço padrão do Spike evita
 * surpresas nesta fixture. */
ENTRY(_start)

MEMORY
{
    RAM (rwx) : ORIGIN = 0x80000000, LENGTH = 64K
}

SECTIONS
{
    .text : { *(.text.start) *(.text*) } > RAM
    .data : { *(.data*) } > RAM
    .bss (NOLOAD) : { *(.bss*) *(COMMON) } > RAM

    .tohost (NOLOAD) : {
        . = ALIGN(8);
        PROVIDE(tohost = .);
        . += 8;
        PROVIDE(fromhost = .);
        . += 8;
    } > RAM

    _stack_top = ORIGIN(RAM) + LENGTH(RAM);
}
