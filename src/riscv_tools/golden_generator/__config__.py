"""Define os padrões da geração de um golden de referência pelo Spike.

Ver core.py. Sobrescritos em `toolchain:` / `emulator:` no config.yaml
de um projeto.
"""

from typing import Any

DEFAULTS: dict[str, dict[str, Any]] = {
    "toolchain": {
        "nm": "riscv32-unknown-elf-nm",
    },
    "emulator": {
        # Nome ou caminho do binário `spike`. O padrão acha o que a
        # instalação da toolchain da workstation põe no PATH.
        "spike_bin": "spike",
        # Símbolo HTIF que todo binário de teste ligado com crt0 define
        # e no qual escreve um valor diferente de zero ao terminar (ver
        # link.ld/crt0.S no projeto consumidor); o Spike sai com ele.
        # Convenção padrão do Spike/riscv-tests, então "tohost"
        # raramente precisa ser sobrescrito.
        "tohost_symbol": "tohost",
        # Símbolo em que o Spike começa a executar (o entry_symbol de
        # generate_golden): "_start" (o rótulo usual de entrada do
        # crt0), a menos que o projeto o chame de outro nome, por
        # exemplo um projeto com um bootloader compartilhado fixo cujo
        # vetor de reset não se chama "_start".
        "entry_symbol": "_start",
        # Segundos de espera até um teste escrever no tohost antes de
        # desistir.
        "timeout_s": 60,
        # Fontes (relativas à raiz do projeto) ligadas no ELF que o
        # Spike roda e não na imagem do próprio teste. Um projeto cuja
        # imagem termina em código que mora em outro lugar no hardware
        # (uma rotina da memória de boot num endereço fixo) dá aqui ao
        # Spike um substituto, mais os símbolos tohost/fromhost de que
        # ele precisa. Vazia: o Spike roda a imagem do próprio teste
        # (ou, com o legado paths.golden_linker_script, o teste ligado
        # com paths.boot_memory).
        "sources": [],
        # Argumentos extras do gcc para esse ELF (por exemplo um -D que
        # faz o arquivo specs da plataforma deixar de fora o endereço
        # fixo do hardware).
        "gcc_flags": [],
    },
}
