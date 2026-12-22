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

Os testes que precisam do GHDL, do GCC RISC-V, do Spike ou de outra ferramenta externa são pulados quando ela não existe. Com a variável `RISCV_TOOLS_REQUIRE_TOOLS` definida, esse pulo vira falha, para que um ambiente sem a ferramenta não passe como verde sem rodar o teste. A imagem de testes da seção 3 define a variável. A libstdc++ é a exceção: a imagem não a traz, e os testes que a pedem seguem pulados.

A cobertura de linha e de ramo sai de `uv run pytest --cov`. A execução da suíte inteira falha quando a cobertura fica abaixo do mínimo de `fail_under` em `[tool.coverage.report]` do `pyproject.toml`, que só sobe. Uma execução de poucos arquivos cobre pouco por natureza, então ela leva `--no-cov`. O CI publica o relatório (`coverage.xml` e `htmlcov`) como o artefato `coverage-report` do job `Python: Unit-Test`; os testes afirmam com `assert`, e o pytest mostra os dois valores comparados quando uma afirmação falha. O documento de cada módulo lista seus pré-requisitos e os testes que o cobrem. Os testes verificam o ferramental deste pacote; o processador é verificado pelas suítes do projeto consumidor.

`tests/test_static_analysis.py` roda o `deptry` sobre o pacote inteiro, por isso não pertence a nenhum módulo em particular. O estilo e os tipos seguem a configuração da organização e são conferidos pelo `riscv-tools check-guides`.

## 3. Testes no Docker

O `Dockerfile` parte da imagem `ci-elf` que o [Infra](https://github.com/insper-riscv/Infra) publica (`ghcr.io/insper-riscv/ci-elf`, descrita em `docs/pt-br/docker/ci-elf.md` daquele repositório). Ela traz o GHDL, o GCC RISC-V com picolibc, o Spike com o módulo de debug longe do endereço 0 e o `uv`. O `Dockerfile` acrescenta as dependências deste projeto, de modo que nada é pulado. A imagem também liga a cobertura e a variável `RISCV_TOOLS_REQUIRE_TOOLS`.

```bash
docker build -t riscv-tools-tests .
docker run --rm --security-opt=no-new-privileges --cap-drop all --cap-add DAC_OVERRIDE \
    -v "$PWD:/workspace" riscv-tools-tests
docker run --rm --security-opt=no-new-privileges --cap-drop all --cap-add DAC_OVERRIDE \
    -v "$PWD:/workspace" riscv-tools-tests tests/test_sim_runner.py -v --no-cov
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
