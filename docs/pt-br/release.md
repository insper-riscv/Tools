# Publicação de uma Versão

Como uma mudança vira uma versão publicada do `riscv-tools`.

## 1. O que Acontece em Cada Merge na `main`

1. O workflow `ci` roda no commit da `main`.
2. Com o `ci` verde, o workflow `release` lê a versão do `pyproject.toml`.
3. Se a tag `v<versão>` ainda não existe, o `release` constrói o wheel e o sdist, calcula o `SHA256SUMS` dos dois, atesta a proveniência de cada arquivo e cria o release com eles e as notas geradas pelo GitHub.
4. Se a tag existe, nada é publicado.

Uma execução manual do `release` também só publica se o `ci` já terminou verde no commit da `main` que ela vai publicar; sem isso o workflow falha antes de construir qualquer arquivo.

Um pull request que muda código ou configuração sobe a versão, e por isso cada um deles gera um release novo quando entra.

## 2. O que o Pull Request de uma Versão Atualiza

| Arquivo | O que muda |
| :--- | :--- |
| `pyproject.toml` e `uv.lock` | A versão nova, com o mesmo número nos dois |
| `CHANGELOG.md` | Uma seção com a versão e a data, com o que foi corrigido, alterado ou adicionado |
| `CITATION.cff` | Os campos `version` e `date-released` com a versão e a data do release |

## 3. Verificar um Release

Depois da publicação, o release traz o wheel, o sdist e o `SHA256SUMS`. Confira os checksums, a proveniência e o commit marcado pela tag:

```bash
gh release download v<versão> --repo insper-riscv/Tools --dir dist
cd dist && sha256sum --check SHA256SUMS && cd ..
gh attestation verify dist/riscv_tools-<versão>-py3-none-any.whl --repo insper-riscv/Tools
gh release view v<versão> --repo insper-riscv/Tools --json targetCommitish
```

A atestação prova que o arquivo foi construído pelo workflow `release` deste repositório.

## 4. Instalar a Partir do Wheel

```bash
uv tool install ./dist/riscv_tools-<versão>-py3-none-any.whl
riscv-tools --help
```

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../LICENSE).
