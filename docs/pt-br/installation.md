# Instalação

🌐 [Português](installation.md) · [English](../en/installation.md)

## 1. A partir do pacote publicado

Cada versão do `riscv-tools` é publicada na [página de releases](https://github.com/insper-riscv/Tools/releases) com um pacote `riscv_tools-<versão>-py3-none-any.whl`. Com o [uv](https://docs.astral.sh/uv/) instalado, o comando abaixo instala o `riscv-tools` num ambiente isolado e o põe no `PATH`:

```bash
uv tool install https://github.com/insper-riscv/Tools/releases/download/v<versão>/riscv_tools-<versão>-py3-none-any.whl
riscv-tools --version
```

O pacote exige o Python 3.14, que o `uv` baixa sozinho. Para atualizar, repita o comando com a versão nova.

## 2. A partir do código

```bash
git clone https://github.com/insper-riscv/Tools.git
cd Tools
uv sync
uv run riscv-tools --version
```

## 3. Ferramentas externas

Cada comando usa as ferramentas que a [referência de comandos](commands.md) e o documento do módulo listam. Um projeto criado por `new-project` roda tudo pelo script `rt`, que usa a imagem `ghcr.io/insper-riscv/dev_tools` e o Quartus do computador, como descrevem os [pré-requisitos](../../README.md).

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../LICENSE).
