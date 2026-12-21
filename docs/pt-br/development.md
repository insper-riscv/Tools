# Desenvolvimento

🌐 [Português](development.md) · [English](../en/development.md)

## 1. Organização do pacote

`riscv-tools` é um pacote Python com um módulo por responsabilidade, todos listados no [índice da documentação](README.md). Os módulos que têm valores padrão os guardam no seu `__config__.py`, e o `config.yaml` do projeto consumidor sobrescreve esses padrões, como descreve a [referência de configuração](configuration.md).

Os comandos que usam ferramentas externas rodam em um computador com todas instaladas ou nas imagens Docker de CI do repositório [Infra](https://github.com/insper-riscv/Infra).

## 2. Testes

```bash
uv sync --group dev
uv run pytest
```

Os testes que precisam do GHDL, do GCC RISC-V ou do Spike são pulados quando a ferramenta não existe. O documento de cada módulo lista seus pré-requisitos e os testes que o cobrem. Os testes verificam o ferramental deste pacote; o processador é verificado pelas suítes do projeto consumidor.

`tests/test_static_analysis.py` roda o `deptry` sobre o pacote inteiro, por isso não pertence a nenhum módulo em particular. O estilo e os tipos seguem a configuração da organização e são conferidos pelo `riscv-tools check-guides`.

## 3. Testes no Docker

O `Dockerfile` parte da imagem `ci-elf` que o [Infra](https://github.com/insper-riscv/Infra) publica (`ghcr.io/insper-riscv/ci-elf`, descrita em `docs/pt-br/docker/ci-elf.md` daquele repositório). Ela traz o GHDL, o GCC RISC-V com picolibc, o Spike com o módulo de debug longe do endereço 0 e o `uv`. O `Dockerfile` acrescenta as dependências deste projeto, de modo que nada é pulado.

```bash
docker build -t riscv-tools-tests .
docker run --rm --security-opt=no-new-privileges --cap-drop all --cap-add DAC_OVERRIDE \
    -v "$PWD:/workspace" riscv-tools-tests
docker run --rm --security-opt=no-new-privileges --cap-drop all --cap-add DAC_OVERRIDE \
    -v "$PWD:/workspace" riscv-tools-tests tests/test_sim_runner.py -v
```

O contêiner roda como `root` e a pasta montada é do seu usuário; a capacidade `DAC_OVERRIDE` é a única que ele mantém, para escrever nela.

A imagem base é a `latest` da `ci-elf`. Para testar contra uma publicação específica, passe a tag `sha-` dela:

```bash
docker build --build-arg TOOLCHAIN_IMAGE=ghcr.io/insper-riscv/ci-elf:sha-<commit> \
    -t riscv-tools-tests .
```

O job `Python: Unit-Test` do workflow `ci` monta esta imagem e roda a suíte em cada pull request e push na `main`. O job é pulado quando as mesmas entradas já passaram, como numa mudança só de documentação.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../LICENSE).
