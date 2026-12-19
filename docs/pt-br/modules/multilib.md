# `multilib`

Confere em qual biblioteca (picolibc, `libgcc` e `libstdc++`) um `-march` e um `-mabi` caem. O GCC escolhe uma das variantes pré-compiladas da toolchain e, quando nenhuma combina, usa a biblioteca padrão sem avisar. O programa então liga, e o problema só aparece no hardware, como instrução ilegal, ou no desempenho, como multiplicação feita em software.

## 1. Modos

O comando é `check-multilib` e não precisa de `--config`. Cada execução usa um modo.

| Modo | O que confere |
| :--- | :--- |
| `--march X --mabi Y` | O par dado |
| `--profile NOME` (opção global) | O par que o Tools deriva do perfil |
| `--platform ARQUIVO` | O par do bloco `core` da plataforma |
| `--profile NOME` com `--platform ARQUIVO` | O perfil no lugar do da plataforma, com os extras dela |
| `--all [PASTA ...]` | Toda plataforma e todo perfil de toda especificação de perfis das pastas (sem pasta, a de `--root`) |

Uma plataforma é qualquer YAML com um bloco `core` com `xlen`, `base` e `extensions`, e os `hints` de um molde do `new-project` contam como extensões. Uma especificação de perfis é o YAML que o [`profiles`](profiles.md) expande, como o `profiles/matrix.yaml` do Core. As pastas `.git`, `.venv`, `venv`, `node_modules` e `build` ficam de fora. Pares repetidos são conferidos uma vez, com todas as origens. Os submódulos precisam estar no disco para entrar na busca.

A matriz do Core tem mais de cem mil perfis com a manipulação de bits, então o `--all` confere uma amostra (cada extensão sozinha e combinações espalhadas) e os perfis que escolhem uma biblioteca (a base, `M`, `Zmmul` e `B`), e não cada perfil.

```bash
uv run riscv-tools check-multilib --march rv32imv --mabi ilp32
uv run riscv-tools --profile rv32im_zicsr check-multilib
uv run riscv-tools --root <Platform> check-multilib --platform src/test/board/de0-cv/platform.yaml
uv run riscv-tools check-multilib --all <Core> <Insper-RISC-V> --json
```

| Opção | Efeito |
| :--- | :--- |
| `--gcc` | O compilador da toolchain, por padrão `riscv32-unknown-elf-gcc` |
| `--readelf` | O `readelf` da toolchain, por padrão o que acompanha o `--gcc` |
| `--libs-build` | O gerador da imagem, por padrão `libs-build`; com os fontes dele, uma variante sem biblioteca pré-compilada passa |
| `--json` | Imprime o documento JSON do Tools no lugar do texto |

## 2. Como confere

1. Compila um objeto vazio com o par e lê a arquitetura que o próprio compilador grava nele, já com as extensões implícitas (`M` traz `Zmmul`, `V` traz `F` e `D`).
2. Pergunta a pasta da variante (`-print-multi-directory`) e o caminho de `libc.a`, `libm.a`, `libgcc.a`, `crt0.o`, `libstdc++.a` e `libsupc++.a`, sempre com `--specs=picolibc.specs`.
3. Lê cada objeto desses arquivos com `readelf -h -A`. A largura e a ABI saem do cabeçalho ELF, e a arquitetura sai do atributo `Tag_RISCV_arch`. O nome do diretório não decide nada.

O atributo diz as extensões que o compilador pôde usar, e não quais instruções ele emitiu. A conferência é portanto conservadora, e reprova uma biblioteca compilada com uma extensão a mais mesmo que nenhuma instrução dela esteja no código.

## 3. Resultados

| Código | Severidade | Quando |
| :--- | :--- | :--- |
| `march-refused` | Erro | O GCC recusa o par |
| `root-fallback` | Erro | Caiu na biblioteca padrão e ela não é a certa, porque tem outra largura ou ABI ou porque existe uma variante sem extensão a mais que serve melhor |
| `wrong-width` | Erro | A biblioteca tem outra largura |
| `abi-mismatch` | Erro | A biblioteca foi feita para outro `-mabi` |
| `extra-extension` | Erro | A biblioteca usa uma extensão que o pedido não tem |
| `no-arch-attribute` | Erro | Nenhum objeto do arquivo grava a arquitetura, então não há como conferir |
| `library-missing` | Erro ou aviso | Arquivo não encontrado, erro para os da linguagem C e aviso para os do C++ |
| `library-generated` | Nota | A imagem não traz a biblioteca da variante, mas o `libs-build` e os fontes dele existem e a geram; só os arquivos que a imagem traz na pasta da variante são conferidos |
| `empty-library` | Nota | O arquivo não tem objeto algum, logo não tem código |
| `partial-arch-attribute` | Nota | Só parte dos objetos do arquivo grava a arquitetura |
| `unused-extension` | Nota | Extensões pedidas que a biblioteca não usa |

O pedido passa quando não há erro. A biblioteca padrão é legítima quando nenhuma variante compatível oferece mais que ela. É o caso de `rv32i_zicsr`, porque as variantes com `Zicsr` exigem `F`.

| Saída | Significado |
| :--- | :--- |
| Texto | Um bloco por par, com `OK` ou `FAIL`, a pasta escolhida, as origens e os achados, e a contagem no fim |
| `--json` | O [envelope do Tools](app_api.md), com `data.requests` (par, arquitetura expandida, pasta, bibliotecas com extensões e ABIs, achados) e `data.unreadable` (arquivos inválidos). Uma reprovação tem `error.code` igual a `check_failed` |
| Status | `0` quando tudo passa e `1` quando um pedido reprova, um arquivo não é lido ou a toolchain falta |

Precisa da toolchain no `PATH`, que as imagens `ci-elf` e `dev_tools` do [Infra](https://github.com/insper-riscv/Infra) trazem.

## 4. Testes

| Teste | O que verifica |
| :--- | :--- |
| `tests/test_multilib.py` | A leitura da arquitetura, dos cabeçalhos e do `readelf`, cada código de resultado com um GCC e um `readelf` falsos, a descoberta de plataformas e especificações, os modos, os status e o JSON do comando, e, onde há toolchain, o par padrão e a recusa do `Q` no GCC real. |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
