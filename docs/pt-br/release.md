# Publicação de uma Versão

Como uma mudança vira uma versão publicada do `riscv-tools`.

## 1. O que Acontece em Cada Merge na `main`

1. O workflow `ci` roda no commit da `main`.
2. Com o `ci` verde, o workflow `release` lê a versão do `pyproject.toml`.
3. Se a tag `v<versão>` ainda não existe, o `release` constrói o wheel e o sdist, e cria o release com os dois arquivos e as notas geradas pelo GitHub.
4. Se a tag existe, nada é publicado.

Um pull request que muda código ou configuração sobe a versão, e por isso cada um deles gera um release novo quando entra.

## 2. O que o Pull Request de uma Versão Atualiza

| Arquivo | O que muda |
| :--- | :--- |
| `pyproject.toml` e `uv.lock` | A versão nova, com o mesmo número nos dois |
| `CHANGELOG.md` | Uma seção com a versão e a data, com o que foi corrigido, alterado ou adicionado |
| `CITATION.cff` | Os campos `version` e `date-released` com a versão e a data do release |

## 3. Verificar um Release

Depois da publicação, o release traz o wheel e o sdist. Confira o conteúdo contra o commit marcado pela tag:

```bash
gh release download v<versão> --repo insper-riscv/Tools --dir dist
gh release view v<versão> --repo insper-riscv/Tools --json targetCommitish
```

## 4. Instalar a Partir do Wheel

```bash
uv tool install ./dist/riscv_tools-<versão>-py3-none-any.whl
riscv-tools --help
```

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../LICENSE).
