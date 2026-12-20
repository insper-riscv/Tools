"""Define os padrões da compilação dos testes em ELF/bin/mif/hex.

O config.yaml de um projeto os sobrescreve em `isa:` / `toolchain:`.
"""

from typing import Any

DEFAULTS: dict[str, dict[str, Any]] = {
    "toolchain": {
        "gcc": "riscv32-unknown-elf-gcc",
        "objcopy": "riscv32-unknown-elf-objcopy",
        # Biblioteca C contra a qual os testes ligam: "none"
        # (-nostdlib, o projeto fornece o que precisa por
        # paths.syscalls) ou "picolibc" (a da própria toolchain, para um
        # GCC construído com ela).
        "libc": "none",
        # C++ sobre a picolibc (`src.cc`, `src.cpp`): liga a libstdc++,
        # o linker script de C++ e os objetos que registram os quadros
        # de unwind. Precisa de libc "picolibc" ou de um arquivo specs
        # feito com `cxx: true`, e de uma toolchain construída com
        # libstdc++.
        "cxx": False,
        # O driver g++; por padrão o do gcc com g++ no lugar.
        "gxx": None,
        # Flags extras só das fontes C++, como ["-fno-exceptions",
        # "-fno-rtti"] para um programa menor.
        "cxx_options": [],
        # Flags extras das fontes C e assembly de um teste (o teste e
        # paths.sources), como ["-DCONFIG_X=1"] ou uma flag de aviso;
        # nunca do teste C++ em si (ver cxx_options) nem da memória de
        # boot.
        "cflags": [],
        # Um arquivo specs do GCC (caminho relativo à raiz do projeto)
        # que descreve a plataforma: ele inclui o picolibc.specs e
        # acrescenta o mapa de memória e o crt0 a usar (ver o
        # rv-fpga.specs de insper-riscv/Testes). Quando definido, os
        # testes são compilados como programas hospedados com
        # `--specs=<file>` e ligam contra o crt0 e o linker script da
        # própria toolchain, então paths.crt0 e paths.linker_script não
        # são necessários, e `libc` é ignorado.
        "specs": None,
        # Pasta (relativa à raiz do projeto) das bibliotecas feitas sob
        # demanda (`riscv-tools build-libs`). Quando definida, um teste
        # cujo `-march` não tem biblioteca na imagem liga contra as
        # desta pasta, que vêm antes das da imagem.
        "libs_cache": None,
        # O gerador da imagem; por padrão `libs-build`.
        "libs_build": None,
        # O modelo de threads da libstdc++, "single" ou "posix"; por
        # padrão posix num projeto C++ de FreeRTOS cujas pastas de
        # include têm o pthread.h do port.
        "threads": None,
    },
    "isa": {
        "base": "i",  # sempre implícita, nunca escrita no cabeçalho do teste
        # Ordem canônica pela qual as letras de extensão padrão do
        # RISC-V são ordenadas antes de irem para o fim da string da ISA
        # base, então "// RV32_EXT: A,M" e "// RV32_EXT: M,A" se
        # normalizam na mesma string march.
        "canonical_order": "MAFDQLCBJTPVNH",
    },
    "paths": {
        # Tudo específico do projeto (caminhos dentro do repositório que
        # CONSOME, não deste pacote), sem padrão genérico sensato.
        "include_dir": None,
        # Opcional: mais pastas de -I depois de include_dir, relativas à
        # raiz do projeto (os cabeçalhos de uma biblioteca que o projeto
        # constrói).
        "include_dirs": [],
        # Opcional: arquivo de startup e linker script do próprio
        # projeto. Deixe os dois sem valor com toolchain.specs, que
        # escolhe os da toolchain.
        "crt0": None,
        "linker_script": None,
        # Opcional: fontes (relativas à raiz do projeto) compiladas em
        # cada teste, para as partes do runtime que são da própria
        # plataforma (por exemplo o _exit em que termina o crt0 da
        # toolchain, e a função write do stdout). Não a memória de boot.
        "sources": [],
        "build_dir": None,
        # Cada um tem uma pasta <name>/ por teste (src.c em c_dir, src.S
        # em asm_dir), opcionalmente com um golden.json nos testes do
        # tipo "memory" (ver cli.discover_tests), sem separação
        # real/sim: o tipo do teste decide onde ele compila e roda (real
        # sempre; sim só no tipo "unit", ver cli.cmd_compile).
        "c_dir": None,
        "asm_dir": None,
    },
}
