# `core_map`

🌐 [Português](core_map.md) · [English](../../en/modules/core_map.md)

Lê o núcleo da plataforma: o perfil, o `-march` e o `-mabi`, o `boot_config.h` e os núcleos e memórias de boot que são recusados.

## 1. O núcleo da plataforma

O `platform.yaml` não tem nome de perfil. Ele descreve o núcleo no bloco `core`, e o Tools infere dele o perfil da especificação do Core, que a plataforma localiza em `profiles:`, um caminho relativo ao `platform.yaml` (o `profiles/matrix.yaml` do Core).

```yaml
core:
  xlen: 32          # 32 ou 64 (RV32 ou RV64)
  base: I           # I ou E (32 ou 16 registradores)
  extensions:       # ou `extensions: []`
    - M
    - Zicsr
    - Zicclsm
    - Zicntr
    - Zihpm
    - Zifencei
    - Zimop
    - Zicond
    - Zihintntl
    - Zihintpause
    - Interrupts
    - Sscofpmf
    - AccessFaults
profiles: ../../../Core/profiles/matrix.yaml
```

As chaves são `xlen`, `base` e `extensions`, em minúsculas, e os nomes das extensões não diferenciam maiúsculas. O módulo `riscv_tools.core_map.core_profile` faz a inferência.

| Regra | Efeito |
| :--- | :--- |
| Extensões da matriz (`M`, `Zmmul`, `Zicsr`, `Zicntr`, `Zihpm`, `Zifencei`, `Zicclsm`, `Zimop`, `Zicond`, `B`, `Zba`, `Zbb`, `Zbs`, `Zbc`, `Zbkb`, `Zbkc`, `Zbkx`, `Zca`, `Zcb`, `Zcmp`, `Zcmt`, `Zcmop`, `Zce`, `Zilsd`, `Zclsd`) | Escolhem o perfil `rv<xlen><base>` com as extensões na ordem canônica do nome, como `rv32im_zicclsm_zicntr_zihpm_zifencei` |
| Extensões que a matriz não lista (`Ztso`, `Zihintntl`, `Zihintpause`, `Interrupts`, `Sscofpmf`, `AccessFaults`, `U`, `Sdext`, `Sdtrig`, `Smrnmi`, `Smepmp`, `C`; também `Zimop` e `Zicond` se a matriz não as lista) | São os extras, ligados por cima do perfil |
| Normalização | `M` implica `Zmmul`; `Zicntr` e `Zihpm` implicam `Zicsr`; `B` implica `Zba`, `Zbb` e `Zbs`; `Zbc` implica `Zbkc`; `C`, `Zcb`, `Zcmp` e `Zcmop` implicam `Zca`; `Zcmt` implica `Zca` e `Zicsr`; `Zce` implica `Zca`, `Zcb`, `Zcmp`, `Zcmt` e `Zicsr`; `Zclsd` implica `Zilsd` e `Zca`. Listar `Zicsr` junto de `Zicntr` ou `Zihpm` é aceito, e o nome inferido não o cita |
| Erro | Extensão desconhecida ou repetida; a extensão `Q`, que o GCC 16.1.0 não suporta; combinação que a matriz recusa (`M` com `Zmmul`); `xlen: 64` sem base `rv64` na matriz; `isa` no lugar de `base` ("a chave se chama base"); `type` no lugar de `xlen`; chave desconhecida ou ausente |
| Migração | `profile:` e `extras:` são recusados, com a mensagem do bloco que os substitui: `profile: rv32em_zicntr` vira `xlen` 32, `base` E e `extensions` M, Zicntr |

Do perfil saem:

| Saída | Conteúdo |
| :--- | :--- |
| Pacote VHDL | `RVE` (verdadeiro no RV32E) e um `ISA_<EXTENSÃO>` booleano por extensão do núcleo (uma constante por linha da [tabela de extensões](extensions.md), como `ISA_M`, `ISA_ZICSR`, `ISA_ZBA`, `PRIV_M_INTERRUPTS` e `PRIV_ACCESS_FAULTS`) |
| `config.yaml` | `isa.base`, que escolhe o `-march` e o `-mabi` dos programas e da memória de boot (`rv32e` com `ilp32e`, os demais com `ilp32`), e o `sim.config_pkg`, o texto do `config_pkg` do perfil que o runner compila no lugar do `config_pkg.vhd` das fontes (a base e as extensões do núcleo são constantes desse pacote, não generics do topo) |

`--profile NOME`, opção global do `riscv-tools`, troca só a parte do perfil da matriz, sem editar a plataforma, para rodar a mesma plataforma sobre vários perfis numa matriz de testes. As extensões que a matriz não lista continuam ligadas. Vale para o `generate-memory-map` (escreve o pacote daquele perfil), para o `platform sync` e para todo comando que lê a configuração. Um nome que a especificação não lista é rejeitado antes de qualquer coisa rodar.

A `Sscofpmf` exige `Zihpm` e `Interrupts`, e a `Sdext`, o modo de depuração do núcleo, exige `Zicsr`; a geração falha sem eles. Toda chave que nem o perfil nem os extras ligam sai `false` no pacote. Uma plataforma sem `profiles:` guarda só o nome do perfil, na ordem da matriz do Core. O `config_pkg` dela liga, mesmo assim, cada extensão que o `core` lista.

```bash
uv run riscv-tools --root <projeto> --profile rv32em_zicsr generate-memory-map --platform src/platform/platform.yaml
```

### 1.1. O `-march`, o `-mabi` e o multilib

O bloco `core` também diz como um programa é compilado para o núcleo. O módulo `riscv_tools.core_map.march` escreve o `-march` nesta ordem.

1. `rv32i` ou `rv32e` (`rv64i` ou `rv64e` com `xlen: 64`), com um `m` quando o núcleo tem `M` e um `b` quando tem `B` (`Zba`, `Zbb` e `Zbs`).
2. As extensões da matriz, cada uma como `_<nome>`, na ordem da matriz do Core (`Zicclsm`, `Zicsr`, `Zicntr`, `Zihpm`, `Zifencei`, `Zimop`, `Zicond`, `Zmmul`, depois as de manipulação de bits e as comprimidas, com `Zilsd` e `Zclsd` entre `Zcmop` e `Zce`). Uma extensão que outra liga fica fora, e `Zce` toma o lugar de `Zca`, `Zcb`, `Zcmp` e `Zcmt`. `Zicntr`, `Zihpm` e `Zcmt` escrevem também `_zicsr`, que o GCC pede explícito.
3. `Ztso`, `Zihintntl` e `Zihintpause`, que o GCC aceita no `-march`.

A extensão `C` é outro nome do `Zca`, com o mesmo `-march` e o mesmo multilib, e o `Zclsd` usa a variante comprimida.

`Interrupts`, `Sscofpmf` e `AccessFaults` não são ISA e ficam fora do `-march`. O `-mabi` é `ilp32` na base I e `ilp32e` na base E (`lp64` e `lp64e` com `xlen: 64`). Só a base, a multiplicação, as instruções comprimidas e a letra `B` (`Zba`, `Zbb` e `Zbs` juntas) escolhem a biblioteca do picolibc. Sem extensão comprimida e sem `B` há seis multilibs, os da tabela. Com qualquer uma de `Zca`, `Zcb`, `Zcmp`, `Zcmt`, `Zcmop` ou `Zce`, a variante ganha o `c` e o sufixo `_zca` (`rv32ic_zca`, `rv32ic_zmmul_zca`, `rv32imc_zmmul_zca` e as mesmas na base E e em 64 bits). Com `B`, o sufixo `_zba_zbb_zbs` vai no fim (`rv32im_zmmul_zba_zbb_zbs`, `rv32imc_zmmul_zca_zba_zbb_zbs`), então vinte e quatro multilibs cobrem a matriz de uma largura. Um núcleo com só uma ou duas das três extensões de bits usa a biblioteca sem elas, como o compilador escolhe. A imagem não traz biblioteca compilada com `Zcb`, `Zcmp` ou `Zcmt`.

| Base | Sem multiplicação | `Zmmul` | `M` |
| :--- | :--- | :--- | :--- |
| I | `.` | `rv32i_zmmul/ilp32` | `rv32im_zmmul/ilp32` |
| E | `rv32e/ilp32e` | `rv32e_zmmul/ilp32e` | `rv32em_zmmul/ilp32e` |
| I, 64 bits | `rv64i/lp64` | `rv64i_zmmul/lp64` | `rv64im_zmmul/lp64` |
| E, 64 bits | `rv64e/lp64e` | `rv64e_zmmul/lp64e` | `rv64em_zmmul/lp64e` |

No GCC da imagem o padrão é `rv32i`, a variante `rv32i/ilp32` é a raiz de `lib/` e o `-print-multi-directory` a escreve como `.`; a multiplicação `M` usa a variante `rv32im_zmmul`. Com `march: true` na seção `specs` (seção 2 de [`memory_map`](memory_map.md)), o arquivo de specs ganha a regra abaixo, para o programa compilado sem `-march` pegar o par do núcleo.

```text
*self_spec:
%{march=rv32i:%<march=* %<mabi=* -march=rv32im_zicsr_zicntr -mabi=ilp32}
```

O GCC põe o `-march` padrão na linha de comando antes de ler qualquer spec, e por isso um spec não distingue a opção ausente do padrão. A regra troca o par somente quando o `-march` é o `default_march`, e mantém qualquer outro. Um `-march=rv32i` dado à mão também é o padrão, então recebe o par do núcleo.

### 1.2. O `boot_config.h`

A memória de boot é montada com um fragmento por extensão, e um `.S` escolhe os fragmentos pelo pré-processador. O cabeçalho sai do bloco `core`, então nenhuma chave é escrita duas vezes.

```yaml
generate:
  boot_config_h:
    path: runtime/boot_config.h
```

Uma extensão vale 1 quando está na lista ou quando outra da lista a liga, em qualquer número de passos (`Zce` liga `Zca`, `Zcb`, `Zcmp` e `Zcmt`, e `B` liga `Zba`, `Zbb` e `Zbs`).

| Macro | Vale 1 quando |
| :--- | :--- |
| `RV_ISA_M` | `M` está na lista |
| `RV_ISA_ZMMUL` | `Zmmul` está na lista, ou `M` |
| `RV_ISA_ZICSR` | `Zicsr`, `Zicntr` ou `Zihpm` está na lista |
| `RV_ISA_ZICNTR`, `RV_ISA_ZIHPM`, `RV_ISA_ZIFENCEI`, `RV_ISA_ZICCLSM`, `RV_ISA_ZIMOP`, `RV_ISA_ZICOND` | A extensão está na lista |
| `RV_ISA_ZIHINTNTL`, `RV_ISA_ZIHINTPAUSE`, `RV_PRIV_M_INTERRUPTS`, `RV_ISA_SSCOFPMF`, `RV_PRIV_ACCESS_FAULTS`, `RV_ISA_SDEXT` | O extra está na lista |
| As demais `RV_ISA_<EXTENSÃO>` | A extensão está na lista ou outra da lista a liga |
| `RV_RVE` | A base é E |
| `RV32_TEST_WAIT` | A seção `boot` tem `wait_restart` |

O `RV32_TEST_WAIT` separa os dois builds da memória de boot. Com `boot.wait_restart` ele vale 1, e a memória de boot é a dos testes, que guarda o ponto de espera para onde um teste terminado salta, fixo nesse endereço. Sem a chave ele vale 0, a memória de boot é a de uma aplicação e o ponto de espera não é montado.

### 1.3. Núcleos e memórias de boot que são recusados

Cada regra é um problema da plataforma, achado antes de gerar qualquer arquivo e pelo `check-memory-map`, com o que fazer na mensagem.

| Regra | Condição de rejeição |
| :--- | :--- |
| V-B1 | O tamanho da BOOT_MEMORY (`memory.boot.size`) não é potência de dois |
| V-B2 | `boot.wait_restart` fica a menos de 20 bytes do fim da BOOT_MEMORY, o que o laço de espera ocupa |
| V-I2 | A plataforma tem cache de instruções, memória de instruções no barramento ou uma memória de dados que a busca alcança (`fetch`), e `core.extensions` não tem `Zifencei` |

A extensão `Q` é recusada já na leitura do bloco `core`, porque o GCC 16.1.0 não a suporta. A imagem tem os multilibs de 32 e de 64 bits, então nenhuma largura é recusada pelo toolchain.

`Interrupts`, `AccessFaults`, `U`, `Sdext`, `Sdtrig` e `Smrnmi` exigem `Zicsr`, `Zicntr` ou `Zihpm` em `core.extensions`, e sem um deles a plataforma é recusada antes de qualquer arquivo. O Tools não liga o `Zicsr` por causa delas. Uma variante de `--set` que deixa uma delas sem `ISA_ZICSR` também é recusada. O `--profile` troca a base sem trocar os extras da plataforma, e essa combinação segue o perfil pedido. Nela a exceção da tabela da seção 1.1 de [`config_package`](config_package.md) vale.

A V-I2 existe porque o `fence.i` é a instrução que faz a busca enxergar o que a BOOT gravou, e ele só tem efeito quando a busca pode guardar uma cópia do código ou ler uma memória que a escrita não alcança de imediato.

| A plataforma tem | `Zifencei` |
| :--- | :--- |
| Cache de instruções (`memory.instructions[].cache`) | Exigida |
| Memória de instruções no barramento (`memory.instructions[].on_bus: true`) | Exigida |
| Memória de dados com `fetch: true` | Exigida |
| Só cache de dados | Não exigida, porque a cache de dados nunca guarda código que a busca lê e o `fence.i` só descarregaria dados |
| Nenhuma das anteriores | Não exigida, porque o `fence.i` não tem efeito |

Uma plataforma que lista `Zifencei` sem precisar dela continua válida. A V-I2 vale para a plataforma e não para as variantes do `config_pkg` (seção 1.4 de [`config_package`](config_package.md)), que uma prova formal pode deixar sem `Zifencei`.

O tamanho da BOOT montada contra o da BOOT_MEMORY é conferido antes do hardware pelo `check-boot-size` (seção 6 de [`memory_map`](memory_map.md)), e o linker script gerado repete a conferência com o `ASSERT(. <= ORIGIN + LENGTH)` quando alguém liga a BOOT.

O bloco `core` aceita ainda a chave opcional `riscv_profile`, com o nome de um perfil RISC-V da tabela de extensões ([extensions](extensions.md)), `RVI20U32`, `MC100-32` ou `MC200-32` (todos RV32 com a base I). O Tools recusa a plataforma, ou a variante de `--set`, que não liga tudo o que o perfil obriga, com o nome do que falta, e escreve no `config_pkg` a constante `ISA_PROFILE` com os `assert` correspondentes. Sem a chave o pacote não muda.

| Perfil | Extensões exigidas | `PRIV_PMP_ENTRIES` |
| :--- | :--- | :--- |
| `RVI20U32` | nenhuma além da base I, como no perfil ratificado | qualquer |
| `MC100-32` | `M`, `Zca`, `Zicsr`, `Zicntr`, `Zihpm`, `Zifencei`, `Zicclsm`, `Ztso`, `Interrupts` e `AccessFaults` | 16 ou 64 |
| `MC200-32` | as do `MC100-32`, `Zba`, `Zbb`, `Zbs`, `Zcb`, `Zcmp`, `Zcmt` e `U` | 16 ou 64 |

O bloco `core` aceita também a chave opcional `parameters`, que escolhe como uma extensão é feita. Cada nome é o de uma constante de parâmetro da tabela de extensões, e um `--set` do mesmo nome vale sobre a plataforma. O Tools recusa um nome desconhecido, um valor fora da faixa e uma combinação que o `check_config` recusaria.

```yaml
core:
  xlen: 32
  base: I
  extensions: [M]
  parameters: {MUL_IMPL: ASIC_TREE, MUL_RADIX: 4, MUL_STAGES: 3, DIV_RADIX: 4}
```

| Parâmetro | Valores | Padrão |
| :--- | :--- | :--- |
| `MUL_IMPL` | `FPGA_DSP`, `ASIC_ITER`, `ASIC_TREE`, `ASIC_SYNTH` | `FPGA_DSP` |
| `MUL_RADIX` | 2, 4 (4 só com `ASIC_ITER` ou `ASIC_TREE`) | 2 |
| `MUL_STAGES` | 1 a 4 (outro que 2 só com `ASIC_TREE` ou `ASIC_SYNTH`) | 2 |
| `DIV_IMPL` | `ITER` | `ITER` |
| `DIV_RADIX` | 2, 4 | 2 |
| `PRIV_PMP_ENTRIES` | 0, 16, 64 | 0 |
| `DBG_MODULE` | `true`, `false` | `false` |
| `DBG_JTAG` | `NONE`, `PINS`, `VIRTUAL` | `NONE` |
| `DBG_TRIGGERS` | 0 a 8 | 0 |

Os `DBG_TRACE*` descrevem o trace para os decodificadores, e a leitura da plataforma já confere tipo, faixa e dependências deles. A geração do `config_pkg` recusa um parâmetro `planned` fora do padrão.

## 2. Testes

| Teste | O que verifica |
| :--- | :--- |
| `tests/test_core_profile.py` | O bloco `core` e o perfil inferido (ordem da matriz, `Zicsr` junto de `Zicntr`, extras), `--profile` que mantém os extras, cada erro (extensão desconhecida ou repetida, combinação recusada, `xlen: 64` sem base `rv64`, `isa` no lugar de `base`), a recusa de `profile:` e `extras:` com a migração e o nome sem matriz. |
| `tests/test_march.py` | O `-march`, o `-mabi` e o multilib dos 480 perfis da matriz do Core, com e sem `Zihintntl` e `Zihintpause` (960 casos), contra a tabela medida das seis variantes, e, quando o `riscv32-unknown-elf-gcc` está no `PATH`, o compilador aceitando cada par e escolhendo a biblioteca da tabela, com `libc.a` e `crt0-hosted.o`. |
| `tests/test_boot_config.py` | O `boot_config.h` (uma macro por extensão, `RV_RVE`, `RV32_TEST_WAIT`, a leitura por um `.S`), o `march` do arquivo de specs com o GCC da imagem e o specs sem `march` que não muda, a plataforma sem `boot.wait_restart`, a recusa da extensão `Q`, a V-B1, a V-B2 e a V-I2 na geração e no `check-memory-map`, e o `rv64` aceito. |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
