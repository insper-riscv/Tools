# `runtime_map`

🌐 [Português](runtime_map.md) · [English](../../en/modules/runtime_map.md)

Gera, a partir do mapa da plataforma, o suporte a C++ e os arquivos do FreeRTOS que o programa precisa.

## 1. C++ na plataforma

Um programa C++ precisa de duas coisas a mais do que um C no `rv-fpga.specs`.

1. `cxx: true` na seção `specs` (ou numa entrada de `bank_specs`) gera o arquivo com `*startfile: crt0-hosted%O%s crtbegin%O%s` e `*endfile: crtend%O%s`. O `picolibc.specs` deixa os dois objetos de fora, então nada registraria os quadros de desenrolamento e um `throw` falharia. Como o `*startfile` é redefinido, a opção `--crt0=` do `picolibc.specs` deixa de valer, e por isso o arquivo já escolhe o `crt0-hosted`. O arquivo também faz do `picolibcpp.ld` o linker script padrão, por um `*self_spec` que só age quando o comando não traz `-T`. Sem `cxx`, o arquivo é o de C, byte a byte.
2. `syscalls: {path: ...}` escreve o arquivo C com `getentropy`, `read`, `open` e `close`, que a `libstdc++` pede e a picolibc não dá. O arquivo entra em `paths.sources` do projeto, ao lado do `_exit.c` e do `stdio.c`.

```yaml
generate:
  specs: {path: runtime/rv-fpga.specs, instr: INSTR, data: DATA, data_limit: stdout, cxx: true}
  syscalls: {path: runtime/syscalls.c}
```

O `toolchain.cxx` do projeto liga o lado do compilador (veja [`compiler`](compiler.md)). A `libatomic` está fora do escopo: um `std::atomic` de 8 bytes, e qualquer um numa variante sem a extensão A, fica sem definição.

## 2. FreeRTOS na plataforma

A chave `generate.freertos` (`memory_map/freertos.py`) escreve, a partir do mapa, os três arquivos de que um programa FreeRTOS precisa, de modo que nenhum tamanho seja digitado à mão.

```yaml
generate:
  freertos:
    ld: runtime/freertos.ld
    crt0: runtime/freertos_crt0.S
    atomics: runtime/freertos_atomics.c
    instr: INSTR
    data: DATA
    data_limit: stdout
    stack_size: 8K
    heap_size: 64K
    tls: true
```

| Chave | Significado |
| :--- | :--- |
| `ld` | Caminho do script de ligação. A memória de instruções guarda `.text`, `.rodata` e a imagem de carga de `.data`; a memória de dados guarda `.data`, `.tdata`, `.tbss`, `.bss`, o heap e, no topo, a pilha. Define os símbolos da picolibc, `__stack_top` e `__stack_bottom`, inclusive os `__bothinit_array_*` que rodam os construtores, e mantém `.eh_frame` e `.gcc_except_table`, de que as exceções de C++ precisam. |
| `crt0` | Caminho do código de partida, que prepara `sp`, `gp`, `tp`, `.data` e `.bss`, guarda o hart em `__boot_hart` e não instala `mtvec`, porque o porte do FreeRTOS o faz quando o escalonador começa. |
| `atomics` | Caminho do arquivo C com as chamadas `__atomic_*` de um núcleo sem a extensão A; cada uma desliga as interrupções em volta do acesso. Os tipos são os das declarações embutidas do GCC, então o arquivo compila com `-Werror`. |
| `instr`, `data` | As regiões do programa, como em `generate.specs`. Os dois são necessários quando `ld` é dado. |
| `data_limit` | A faixa reservada onde a memória de dados termina, como em `generate.specs`. |
| `stack_size`, `heap_size` | Tamanhos, como número ou expressão do tipo `8K`. Sem `stack_size`, a pilha é um dezesseis avos da memória de dados; sem `heap_size`, o heap é o que há entre o fim do `.bss` e a pilha. Um tamanho precisa ser positivo e a pilha não pode ser a memória de dados inteira. |
| `tls` | `false` deixa o ponteiro de thread como está. |

Cada caminho é opcional e só os arquivos nomeados são escritos. Uma chave fora desta tabela é recusada, e uma plataforma sem a seção não escreve nada. O `--check` compara os arquivos como os demais.

A fronteira com a memória de boot é que a `BOOT_MEMORY` (`boot_core.S`) salta para o programa com o hart em `a0` e não define `sp`, `gp`, `tp`, `.data` nem `.bss`; o `crt0` gerado aqui define todos. O `_exit` do projeto, que escreve em `tohost`, é o mesmo em que o `exit` termina.

## 3. Testes

| Teste | O que verifica |
| :--- | :--- |
| `tests/test_cxx_generate.py` | `cxx: true` troca o `*startfile`, acrescenta o `*endfile` e o `*self_spec`; sem ele o arquivo não muda; `syscalls` escreve as quatro funções e só vale com `cxx`. |
| `tests/test_freertos_generate.py` | Os três arquivos saem do mapa e só os nomeados são escritos; a memória de dados segue o `data_limit`; a pilha é um dezesseis avos da memória de dados, salvo se `stack_size` disser outra coisa, e o heap fica abaixo dela; os símbolos do runtime; o `crt0` define o que a memória de boot não define; `tls: false`; as chamadas atômicas desligam as interrupções; uma chave desconhecida, uma região ausente, um tamanho não positivo, uma pilha do tamanho da memória de dados e um `tls` que não é booleano são recusados; `--check`. |
| `tests/test_freertos_runtime.py` | Um programa ligado com os arquivos gerados roda com e sem a extensão A, um núcleo sem A não liga sem o arquivo `atomics`, a pilha termina no topo da memória de dados e o heap fica entre o `.bss` e a pilha, limitado por `heap_size`. |
| `tests/test_freertos_cxx.py` | Um programa C++ ligado com o `freertos.ld` roda o construtor global e apanha a exceção que lança. |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
