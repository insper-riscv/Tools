# `libs_build`

Gera sob demanda as bibliotecas de um núcleo e guarda o resultado num cache do projeto. Para C e C++ são a libc, a libm, a `libstdc++`, a `libsupc++` e os cabeçalhos de C++ da variante, feitos pelo `libs-build` da imagem `ci-elf`. Para Rust são `core` e `alloc`, feitos pelo `cargo -Zbuild-std`. Nada disso precisa estar pré-compilado na imagem.

## 1. O comando

O comando é `build-libs` e não precisa de `--config`. O pedido vem de um dos modos de [`check-multilib`](multilib.md): `--march` com `--mabi`, `--platform` ou o `--profile` global.

```bash
uv run riscv-tools build-libs --march rv32imc_zca_zcb_zcmp_zmmul --mabi ilp32
uv run riscv-tools --profile rv32im_zicsr build-libs --print-flags
uv run riscv-tools --root <projeto> build-libs --rust --platform src/de0-cv/platform.yaml --json
```

| Opção | Efeito |
| :--- | :--- |
| `--rust` | Gera `core` e `alloc` de Rust no lugar das bibliotecas C e C++ |
| `--cache` | A pasta do cache; por padrão `build/libs` sob `--root` |
| `--gcc`, `--readelf` | O compilador da toolchain e o `readelf` dele, como em `check-multilib` |
| `--prefix` | A pasta da toolchain com os arquivos `.tag` e `.picolibc.tag`; por padrão a que fica acima do `bin` de `--gcc` |
| `--libs-build` | O gerador de C e C++ da imagem; por padrão `libs-build` |
| `--rustc`, `--cargo` | O compilador e o `cargo` de Rust |
| `--threads` | O modelo de threads da `libstdc++`, `single` (padrão) ou `posix` (seção 3) |
| `--pthread-include` | A pasta com o `pthread.h` do porte; obrigatória com `--threads posix` e recusada sem ele |
| `--dry-run` | Não gera: diz onde estão as bibliotecas, se estiverem em algum lugar |
| `--print-flags` | Imprime só as opções do compilador (ou o `RUSTFLAGS`), para um script ou um SDK |
| `--json` | Imprime o documento JSON do Tools no lugar do texto |

## 2. C e C++

### 2.1. Decisão

O `-march` do pedido perde primeiro as extensões que não mudam o código de uma biblioteca (instruções de sistema, dicas e propriedades da plataforma: `Zicsr`, `Zifencei`, `Zicntr`, `Zihpm`, `Zihintpause`, `Zihintntl`, `Zicbom`, `Zicbop`, `Zicboz`, `Zawrs`, `Zimop`, `Zicclsm`, `Ziccif`, `Ziccrse`, `Ziccamoa`, `Zic64b`, `Za64rs`, `Za128rs` e `Zkt`; o `Zcmop` vira o `Zca` que ele traz), para que dois pedidos que só diferem por elas usem a mesma biblioteca. Em seguida o comando pergunta ao compilador da imagem, com o módulo [`multilib`](multilib.md), a arquitetura que o pedido expande. A imagem só serve quando existe uma variante com a mesma largura, o mesmo ABI e as mesmas extensões e a `libgcc.a`, a `libc.a` e a `libstdc++.a` dela estão na pasta da variante. O GCC lista toda variante com que foi construído, mesmo as que a imagem deixou sem biblioteca, e por isso a lista sozinha não basta. Sem isso, o comando usa o cache e, se faltar, chama o `libs-build`.

### 2.2. Cache

Cada chave tem a sua pasta em `<cache>/<march>-<mabi>-<largura>-<resumo>`, com `-posix` antes do resumo no modelo com threads, e o resumo é o SHA-256 dos campos da chave.

| Campo | De onde vem |
| :--- | :--- |
| `march`, `mabi` | O pedido, sem as extensões da seção 2.1 |
| `width` | 32 ou 64, lido do `march` |
| `picolibc_commit` | A primeira linha de `.picolibc.tag`, no prefixo da toolchain |
| `gcc_commit` | A primeira linha de `.tag`, no prefixo da toolchain |
| `libgcc` | Só existe quando o prefixo tem `.libgcc-root-only`, o marcador da imagem que só traz a `libgcc` e os `crt` do GCC da variante padrão |
| `builder` | Os 16 primeiros dígitos do que `libs-build --digest` imprime, o resumo dos scripts do gerador; um gerador sem essa opção deixa o campo de fora |

Uma pasta só vale quando o `stamp.json` dela repete a chave, existem `libc.a`, `libstdc++.a`, `libsupc++.a`, `picolibc.ld`, `include/bits/c++config.h` e algum `crt0*.o`, e cada `.a` exigida tem no carimbo o SHA-256 dela, igual ao de todas as outras listadas. Na imagem com o marcador, a pasta também precisa de `libgcc.a`, `crtbegin.o` e `crtend.o`, porque sem eles o GCC usaria os da variante padrão.

### 2.3. Interface com a imagem

```bash
libs-build --march <string> --mabi <abi> --width 32|64 --out <pasta>
libs-build --digest
```

O Tools espera na pasta as bibliotecas, os `crt0*.o` (e, na imagem com o marcador da seção 2.2, a `libgcc.a` e os `crt*.o` do GCC), o `picolibc.ld`, a pasta `include` e o `stamp.json` com `picolibc_commit`, `gcc_commit`, `march`, `mabi`, `width` e o `sha256` de cada `.a`. Qualquer status diferente de zero é uma falha, e a causa vem no stderr do gerador.

### 2.4. Opções do compilador

| Opção | Quando | Para quê |
| :--- | :--- | :--- |
| `-isystem<pasta>/include` | Fontes C++ | O `bits/c++config.h` da variante |
| `-B<pasta>/` | Compilação e link | Os `crt0` gerados |
| `-L<pasta>` | Compilação e link | As bibliotecas geradas, antes das da imagem |

O `--specs=picolibc.specs` e o `picolibcpp.ld` continuam os da imagem, porque o build sem multilib não os gera.

## 3. Threads

A `libstdc++` sem threads é o padrão. Com o modelo `posix`, ela é gerada sobre o `pthread.h` do porte, para as exceções, as variáveis `static`, o `std::shared_ptr`, o `std::thread`, o `std::mutex` e o `std::condition_variable`.

| Onde | Como |
| :--- | :--- |
| `compile`, automático | Teste C++ (`toolchain.cxx`) com `FreeRTOS.h` e `pthread.h` nas pastas de include |
| `compile`, escolhido | `toolchain.threads: posix` ou `single` |
| `build-libs` | `--threads posix --pthread-include <pasta>` |

O Tools chama `libs-build ... --threads posix` com a pasta em `LIBS_PTHREAD_INCLUDE`; uma pasta sem `pthread.h` é recusada. A chave do cache ganha o modelo e o resumo dos cabeçalhos dessa pasta, e o `stamp.json` traz `threads`. A compilação de C++ recebe `-D_GLIBCXX_GTHREAD_USE_WEAK=0`, porque numa ligação estática uma referência fraca ao `pthread` não traz a definição. A imagem não tem bibliotecas com threads, então elas são sempre geradas. O programa liga a implementação do `pthread` do porte pelas próprias fontes (`paths.sources`).

## 4. Rust

O alvo e as extensões saem do `-march`. Extensões que o `rustc` não conhece ficam de fora.

| Núcleo | Alvo | Extensões |
| :--- | :--- | :--- |
| 32 bits, base I | `riscv32i-unknown-none-elf` | `-C target-feature` com as do núcleo |
| 32 bits, base I com `A` | `riscv32imac-unknown-none-elf` | Ligadas as do núcleo e desligadas as do alvo que ele não tem |
| 32 bits, base E | `riscv32e-unknown-none-elf` | `-C target-feature` com as do núcleo |
| 64 bits | Especificação própria em JSON, `riscv64i` ou `riscv64e` | Dentro da especificação |

O `cargo build --release -Zbuild-std=core,alloc` roda com `RUSTC_BOOTSTRAP=1` sobre o toolchain estável, num crate vazio, com `debug = 2`, `panic = "abort"` e o bitcode embutido, para servir a um programa com `lto`. O resultado vira um `sysroot` na pasta `rust-<alvo>-<resumo>`, em que o resumo cobre a versão e o commit do `rustc`, o alvo e as extensões. Uma versão nova do Rust gera outra pasta. A pasta vale quando cada biblioteca tem o resumo do carimbo e, num alvo com especificação, o `<alvo>.json` é o da chave.

O programa usa o `sysroot` sem `-Zbuild-std`:

```bash
RUSTFLAGS="$(riscv-tools build-libs --rust --march rv32imc --mabi ilp32 --print-flags)" \
  cargo build --release --target riscv32i-unknown-none-elf
```

Um alvo de 64 bits vem com o caminho do JSON em `target` e pede `-Zjson-target-spec` e `RUSTC_BOOTSTRAP=1`, ditos em `cargo_flags` e `env` do JSON.

A primeira geração baixa do índice do `cargo` as dependências da biblioteca padrão que o `CARGO_HOME` ainda não tem.

## 5. Uso pelo `compile`

O `compile` usa o cache do projeto sem configuração quando a máquina tem o `libs-build` e os fontes dele (`<prefixo>/libs-src`, ou `LIBS_SRC`; a variável `LIBS_PREFIX` troca o `<prefixo>`, que por padrão é o da toolchain), incluindo `gcc-support` na imagem com o marcador da seção 2.2. Para cada teste que liga uma biblioteca C (`toolchain.specs`, `libc: picolibc` ou C++), ele resolve o `-march` do cabeçalho, gera a variante se a imagem não a tiver e põe as opções da seção 2.4 na linha. `toolchain.libs_cache` troca a pasta e `false` desliga; `toolchain.libs_build` troca o gerador.

## 6. Depuração

O `compile` usa `-g` e o `core` e o `alloc` saem com informação de depuração. O cache ganha o arquivo `gdbinit`, com um `set substitute-path` para cada caminho que a informação de depuração grava.

```bash
riscv32-unknown-elf-gdb -x build/libs/gdbinit programa.elf
```

| Caminho gravado | Fonte usado |
| :--- | :--- |
| `../../src` (picolibc) | `<prefixo>/libs-src/picolibc` |
| `/gcc-src/gcc` (`libstdc++`) e `/src/gcc` (`libgcc`) | `<prefixo>/libs-src/gcc` |
| `/rustc/<commit>` | O `rust-src` do `sysroot` do `rustc` |

Um objeto `sources` no `stamp.json`, do caminho gravado para a pasta, vence os dois primeiros.

## 7. Cache e trava

A geração roda numa pasta temporária do próprio cache e entra no lugar por renomeação, então ninguém vê uma pasta pela metade. Uma trava de arquivo por chave (`.<pasta>.lock`, com `flock`) faz dois processos que pedem a mesma variante gerarem uma vez: o segundo espera e encontra a pasta pronta. Uma pasta que não passa na conferência é trocada por renomeação, e o `gdbinit`, que reúne as linhas de todas as chaves, tem uma trava própria e é substituído inteiro.

## 8. Organização do módulo

| Arquivo | Papel |
| :--- | :--- |
| `key.py` | A chave de C e C++, a largura e a retirada das extensões neutras |
| `image.py` | A leitura dos commits em `.tag` e `.picolibc.tag` |
| `choice.py` | A decisão entre a imagem e a geração |
| `stamp.py` | A leitura e a conferência do `stamp.json` e dos hashes |
| `cache.py` | As pastas, a trava, a pasta temporária e a publicação |
| `generate.py` | A chamada do `libs-build` e a geração única por chave |
| `resolve.py` | O pedido inteiro de C e C++ e as opções do compilador |
| `rust_target.py` | O alvo e as extensões de Rust |
| `rust.py` | O `cargo -Zbuild-std`, o `sysroot` e a conferência dele |
| `threads.py` | A escolha do modelo de threads e o resumo dos cabeçalhos |
| `debug.py` | O `gdbinit` |
| `integration.py` | O que o `compile` pede, uma vez por pedido |

## 9. Testes

`tests/test_libs_build.py` usa um GCC falso (o de `check-multilib`) e um `libs-build` falso em bash, que segue a interface da seção 2.3. Verifica a chave, os commits, a decisão, a geração única, o hash alterado, o carimbo de outra chave, a falha do gerador, quatro pedidos ao mesmo tempo, as opções de `compile` e o comando. `tests/test_libs_build_rust.py` usa um `rustc` e um `cargo` falsos para o alvo, o `sysroot`, a geração única, a falha e o comando. `tests/test_libs_build_threads.py` cobre o modelo de threads da seção 3, na chave, no `compile` e no comando. `tests/test_libs_robustness.py` cobre o `gdbinit` sob trava, a troca de uma pasta já publicada, a leitura das variantes, a normalização do `-march` e as recusas de um carimbo ou de uma especificação de alvo inválidos.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
