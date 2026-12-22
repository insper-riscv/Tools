# `markdown_style`

Confere os arquivos `.md` de um repositório contra as regras do guia de Markdown da organização que uma máquina consegue conferir. Nenhuma ferramenta externa lê essas regras, então o Tools as implementa. O módulo é a conferência de Markdown do [guides](guides.md) e vale só para os arquivos da organização, sem `vendor`, submódulos e arquivos gerados.

## 1. Regras

As regras são as do arquivo `referencias/markdown/markdown.yaml` do `.github`. Uma regra desligada no arquivo não roda, e um nome de regra que o módulo não conhece é um erro.

| Regra | Conferência |
| :--- | :--- |
| `no-em-dash` | Nenhum travessão fora de bloco de código |
| `one-colon-per-sentence` | No máximo um `:` por frase de prosa, mesmo quebrada em várias linhas, ou célula de tabela; código, URL, horário e o rótulo em negrito que abre o parágrafo não contam |
| `numbered-sections` | Todo `##` e `###` começa com número, em sequência (`## 1.`, `### 1.1.`, `## 2.`), sem subseção antes da primeira seção; um único `#`, na primeira linha |
| `language-selector` | `README` e `CONTRIBUTING` trazem, nas primeiras linhas, o seletor com os links para as duas versões |
| `footer` | A última linha do arquivo é o direito autoral com o link para o `LICENSE` |
| `code-fence-language` | Toda cerca de abertura de bloco de código traz a linguagem |
| `mirrored-pairs` | `X.md` e `X.en.md` dos arquivos listados existem os dois e têm o mesmo número de seções, tabelas e blocos de código, o que também vale entre `docs/pt-br/X.md` e `docs/en/X.md` |

As regras de conteúdo do guia (histórico, status, redundância, nomes internos) não são conferíveis por máquina e continuam em revisão.

## 2. Arquivo de regras

```yaml
rules:
  no-em-dash: true
  mirrored-pairs:
    files: [README, CONTRIBUTING, AUTHORS]
    suffix: ".en.md"
exclude:
  - "**/vendor/**"
```

A chave `exclude` lista os globs dos arquivos que as regras ignoram; um glob que começa com `**/` vale também na raiz. O `mirrored-pairs` recebe os nomes sem extensão e o sufixo da versão em inglês. Um arquivo numa pasta de um idioma (`docs/pt-br`, `docs/en`) já é de um só idioma e não tem par `.en.md`; as duas árvores se espelham entre si.

## 3. Uso

```python
from pathlib import Path

from riscv_tools.markdown_style import check_markdown

issues = check_markdown(Path("."), ["README.md"], Path("markdown.yaml"))
```

Cada achado é um `Issue` com o arquivo, a linha (0 quando vale para o arquivo inteiro), o nome da regra e a mensagem. O comando `riscv-tools check-guides --lang markdown` é o caminho de uso normal.

## 4. Testes

| Comportamento verificado |
| :--- |
| O travessão em prosa é achado e o de código não |
| Frase e célula com dois dois-pontos falham, e as exceções não contam |
| Seção sem número ou fora de ordem falha |
| O seletor é exigido só de `README` e `CONTRIBUTING` |
| O rodapé é a última linha |
| A frase quebrada em linhas é contada inteira |
| O `#` fora da primeira linha, repetido ou ausente falha |
| `docs/pt-br` e `docs/en` têm o mesmo formato |
| Um `.en.md` sem o par falha |
| Só a cerca de abertura precisa da linguagem |
| Falta a metade ou o formato difere |
| Um README em `docs/pt-br` não precisa de `.en.md`. |
| Os globs de `exclude` deixam o arquivo de fora |
| Uma regra desconhecida é recusada |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
