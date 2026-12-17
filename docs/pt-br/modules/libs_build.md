# `libs_build`

Gera sob demanda a libc, a libm, a `libstdc++` e a `libsupc++` de um `-march` e um `-mabi` que a imagem não traz pré-compilados, e guarda o resultado num cache do projeto. A imagem `ci-elf` carrega só um conjunto pequeno de variantes. O restante sai do `libs-build` da imagem em cerca de 2 minutos, com a mesma saída que o pré-compilado teria.

## 1. O comando

O comando é `build-libs` e não precisa de `--config`. O pedido vem de um dos modos de [`check-multilib`](multilib.md): `--march` com `--mabi`, `--platform` ou o `--profile` global.

```bash
uv run riscv-tools build-libs --march rv32imc_zca_zcb_zcmp_zmmul --mabi ilp32
uv run riscv-tools --profile rv32im_zicsr build-libs --print-link-flags
uv run riscv-tools --root <projeto> build-libs --platform src/de0-cv/platform.yaml --json
```

| Opção | Efeito |
| :--- | :--- |
| `--cache` | A pasta do cache; por padrão `build/libs` sob `--root` |
| `--gcc`, `--readelf` | O compilador da toolchain e o `readelf` dele, como em `check-multilib` |
| `--prefix` | A pasta da toolchain com os arquivos `.tag` e `.picolibc.tag`; por padrão a que fica acima do `bin` de `--gcc` |
| `--libs-build` | O gerador da imagem; por padrão `libs-build` |
| `--dry-run` | Não gera: diz onde estão as bibliotecas, se estiverem em algum lugar |
| `--print-link-flags` | Imprime só as opções de link, para um script ou um SDK |
| `--json` | Imprime o documento JSON do Tools no lugar do texto |

## 2. Decisão

O `-march` do pedido perde primeiro as extensões que não mudam o código de uma biblioteca (`Zicsr`, `Zifencei`, `Zicntr`, `Zihpm` e `Zihintpause`), para que dois pedidos que só diferem por elas usem a mesma biblioteca. Em seguida o comando pergunta ao compilador da imagem, com o módulo [`multilib`](multilib.md), a arquitetura que o pedido expande, e compara com as variantes do GCC e com a padrão.

| Situação | Resultado |
| :--- | :--- |
| Alguma variante tem a mesma largura, o mesmo ABI e as mesmas extensões, e `libc.a` e `libstdc++.a` dela estão na pasta da variante | A imagem serve; nada é gerado e não há opção de link |
| Nenhuma variante combina, ou a variante é listada pelo GCC mas a imagem não traz os arquivos dela | O comando usa o cache e, se faltar, chama o `libs-build` |

O GCC lista toda variante com que foi construído, mesmo as que a imagem deixou sem biblioteca, e nesse caso o driver cai na biblioteca de outra pasta. Por isso a existência dos arquivos na pasta da variante também conta.

## 3. Cache

Cada chave tem a sua pasta em `<cache>/<march>-<mabi>-<largura>-<resumo>`, e o resumo é o SHA-256 dos cinco campos da chave.

| Campo | De onde vem |
| :--- | :--- |
| `march`, `mabi` | O pedido, sem as extensões da seção 2 |
| `width` | 32 ou 64, lido do `march` |
| `picolibc_commit` | A primeira linha de `.picolibc.tag`, no prefixo da toolchain |
| `gcc_commit` | A primeira linha de `.tag`, no prefixo da toolchain |

Uma pasta só vale quando o `stamp.json` dela repete a chave, os arquivos `libc.a`, `libstdc++.a`, `libsupc++.a`, `picolibc.ld` e algum `crt0*.o` existem, e o SHA-256 de cada `.a` é o do carimbo. Uma biblioteca alterada à mão, ou de outra imagem, é gerada de novo.

A geração roda numa pasta temporária do próprio cache e entra no lugar por renomeação, então ninguém vê uma pasta pela metade. Uma trava de arquivo por chave (`.<pasta>.lock`, com `flock`) faz dois processos que pedem a mesma variante gerarem uma vez: o segundo espera e encontra a pasta pronta. A primeira geração avisa no stderr que leva cerca de 2 minutos.

## 4. Interface com a imagem

O Tools chama

```bash
libs-build --march <string> --mabi <abi> --width 32|64 --out <pasta>
```

e espera na pasta `libc.a`, `libm.a` (quando existir), `libstdc++.a`, `libsupc++.a`, `crt0*.o`, `picolibc.ld` e o `stamp.json` com `picolibc_commit`, `gcc_commit`, `gcc_version`, `march`, `mabi`, `width`, `flags` e `sha256` de cada `.a`. Qualquer status diferente de zero é uma falha, e a causa vem no stderr do gerador.

## 5. Link e `compile`

As opções de link são `-L<pasta do cache>`. O driver põe os `-L` da linha de comando antes das pastas da imagem, então a `libc.a` e a `libstdc++.a` do cache vencem as da imagem. A `picolibc.specs` continua a da imagem, porque o build sem multilib não a gera, e o `picolibcpp.ld` e o `crt0` que o cache não traz também vêm dela.

O `compile` usa o cache quando `toolchain.libs_cache` (relativo à raiz do projeto) está definido. Para cada teste, ele resolve o `-march` do cabeçalho, gera a variante se faltar e põe o `-L` na linha de compilação e de link. Com a biblioteca no cache, o teste em C++ dispensa a conferência de que a imagem tem a `libstdc++` da variante. `toolchain.libs_build` troca o gerador.

```yaml
toolchain:
  libc: picolibc
  cxx: true
  libs_cache: build/libs
```

## 6. Organização do módulo

| Arquivo | Papel |
| :--- | :--- |
| `key.py` | A chave do cache, o resumo, a largura e a retirada das extensões neutras |
| `image.py` | A leitura dos commits em `.tag` e `.picolibc.tag` |
| `choice.py` | A decisão entre a imagem e a geração |
| `stamp.py` | A leitura e a conferência do `stamp.json` e dos hashes |
| `cache.py` | As pastas, a trava, a pasta temporária e a publicação |
| `generate.py` | A chamada do `libs-build` e a geração única por chave |
| `resolve.py` | O pedido inteiro e as opções de link |
| `integration.py` | O que o `compile` pede, uma vez por pedido |

## 7. Testes

`tests/test_libs_build.py` usa um GCC falso (o de `check-multilib`) e um `libs-build` falso em bash, que segue a interface da seção 4. Verifica a chave e o resumo, os commits, a decisão, a geração única, o hash alterado, o carimbo de outra chave, a falha do gerador sem pasta restante, quatro pedidos ao mesmo tempo, as opções de `compile` e o comando.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
