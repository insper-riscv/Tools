# `debug_session`

Depura o código-fonte de um programa em C, C++ ou Rust. O `riscv-tools debug` sobe o alvo, o OpenOCD e o GDB com o `-march` e o mapa de memória da plataforma, com o *semihosting* ligado, ou seja, com o programa usando o console e os arquivos do computador.

## 1. Alvos

| `--target` | O que acontece |
| :--- | :--- |
| `spike` (padrão) | Sobe o Spike parado, com as memórias da plataforma, e liga o OpenOCD a ele por `remote_bitbang`. |
| `remote-bitbang` | Liga o OpenOCD a um servidor JTAG que já escuta, como o da simulação ([`jtag_bitbang`](jtag_bitbang.md)). |
| `--adapter arquivo.cfg` | O script do OpenOCD de uma placa substitui o `remote_bitbang`. |

O Debug Module do Spike ocupa os endereços de `0x0` a `0xFFF`. Uma memória inteira nessa faixa, como a `BOOT_MEMORY` de 4 KiB, fica de fora, porque o programa começa no ponto de entrada do ELF. Uma memória que só em parte cai nela é recusada, assim como uma plataforma sem nenhuma memória acima dela.

A ROM de depuração do Spike só funciona com o Debug Module em `0x0`. O comando usa o `spike-debug` quando ele está no `PATH`, e o `spike` nos demais casos. Um Spike compilado com o módulo noutro endereço não para o hart, e o OpenOCD informa `Unable to halt`.

O CLINT da plataforma vem de uma árvore de dispositivos gerada a cada sessão, e precisa do `dtc`. Com a árvore o Spike grava uma ROM de partida em `0x1000`. Numa plataforma com memória ali, como as de placa, o Spike sobe sem CLINT, as interrupções de temporizador não chegam e o comando avisa. Depure um programa assim no JTAG simulado (`--target remote-bitbang`).

## 2. Uso

```bash
riscv-tools debug build/programa.elf --platform platform.yaml
riscv-tools debug build/programa.elf --platform platform.yaml --rust
riscv-tools debug build/programa.elf --platform platform.yaml -ex "break main" -ex continue -ex backtrace
riscv-tools debug build/programa.elf --platform platform.yaml --target remote-bitbang --jtag-port 9824
```

| Opção | Significado |
| :--- | :--- |
| `--march` | Substitui o `-march` da plataforma. |
| `--rust` | Usa o `rust-gdb`. |
| `--gdb` | O GDB a rodar, no lugar de `riscv32-unknown-elf-gdb` ou do `rust-gdb` de `--rust`. |
| `--spike` | O Spike com o Debug Module em `0x0`; o padrão é `spike-debug` quando instalado, e `spike` nos demais casos. |
| `--adapter` | Script do OpenOCD de uma placa, no lugar do `remote_bitbang`. |
| `--jtag-port` | Porta do servidor `remote_bitbang` (padrão 9824). |
| `--gdb-port` | Porta em que o OpenOCD espera o GDB (padrão 3333). |
| `--irlen` | Bits do registrador de instrução do JTAG (padrão 5). |
| `-ex` | Comando do GDB, repetível. Com ele o GDB roda em lote e termina. |
| `--gdb-script` | Mais um script do GDB, como o `gdbinit` das bibliotecas do [`build-libs`](libs_build.md). |
| `--no-load` | Não grava o programa no alvo. |
| `--serve` | Sobe os servidores e espera, para o GDB de um editor. |
| `--files-only` | Só escreve o `openocd.cfg` e o `gdbinit`. |
| `--out` | Pasta onde ficam os scripts e os logs. |

Os caminhos relativos do programa, de `--platform`, `--adapter`, `--gdb-script` e `--out` partem da raiz do projeto (`--root`, ou a pasta atual).

O `riscv-tools debug` termina com o status do GDB e, quando ele é 0, com o status com que o programa saiu pelo *semihosting*. Assim um `main` que devolve 3 faz o comando terminar com 3. O status vem do log do OpenOCD, e um programa que não chega a sair não muda o do GDB. Com `--serve` quem controla a sessão é o editor, e o status do programa não é propagado.

## 3. Semihosting

Compile com `-g` e ligue a camada de *semihosting* da linguagem.

| Linguagem | Como ligar |
| :--- | :--- |
| C | `--oslib=semihost`, por exemplo em `toolchain.cflags`. |
| C++ | `--oslib=semihost` também em `toolchain.cxx_options`. |
| Rust | `riscv-tools debug-semihosting --out src` copia o módulo `semihosting.rs`; declare `mod semihosting;` no crate. |

O módulo Rust tem um único bloco `unsafe`, o da instrução. Um crate com `#![forbid(unsafe_code)]` o põe num crate à parte.

Os caminhos relativos que o programa abre partem da raiz do projeto (`--root`, ou a pasta atual), ou da pasta de `--semihosting-dir`.

> [!WARNING]
> O *semihosting* deixa o programa depurado ler e escrever arquivos deste computador, e a pasta escolhida não é uma barreira: um caminho absoluto sai dela. Depure só programas em que você confia, de preferência dentro de um container. `--no-semihosting` desliga o recurso.

Sem um depurador ligado, o `ebreak` da chamada gera uma exceção. Um programa que roda sozinho é ligado sem essa camada.

## 4. Portas e processos

O OpenOCD escuta só no *loopback*, sem telnet nem servidor Tcl. O Spike abre a porta do `remote_bitbang` em todas as interfaces, então não o rode numa rede em que você não confia. As portas vão de 1 a 65535, e sem `--adapter` a do JTAG e a do GDB são diferentes. O comando recusa começar se a porta do GDB já está ocupada, ou a do JTAG quando é ele que sobe o Spike, e ao terminar para só os processos que ele iniciou.

## 5. Pré-requisitos

- `openocd` e `riscv32-unknown-elf-gdb` no `PATH`, e `rust-gdb` para Rust.
- Um Spike com o Debug Module em `0x0`, para o alvo `spike`.
- `dtc` no `PATH`, para o CLINT da plataforma no Spike.

## 6. Testes

| Teste | O que verifica |
| :--- | :--- |
| `tests/test_debug_session.py` | O mapa, os scripts, o comando do Spike, as portas e o comando `debug`. |
| `tests/test_debug_exit_status.py` | O status do programa lido do log do OpenOCD. |
| `tests/test_debug_clint.py` | A árvore com o CLINT da plataforma, a recusa da ROM sobre a memória e uma interrupção de temporizador no Spike. |
| `tests/test_debug_flow.py` | Uma sessão real em C e C++: parar, andar, pilha, console e leitura de arquivo. Roda onde há `openocd` e `spike-debug`. |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
