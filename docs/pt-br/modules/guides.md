# `guides`

Confere um repositório contra os guias de contribuição da organização (`contributing/` do repositório `insper-riscv/.github`). Cada guia tem as suas ferramentas, e rodá-las uma a uma na máquina de quem desenvolve e de novo no CI deixa os dois resultados diferentes. Este módulo detecta as linguagens do repositório, chama as ferramentas de cada uma com a configuração de referência do `.github` e junta o resultado num só relatório, então o comando é o mesmo nos dois lugares.

## 1. Comando

```bash
riscv-tools --root <repo> check-guides [--lang <lista>] [--format text|json] [--fix] [--list]
```

| Opção | Efeito |
| :--- | :--- |
| `--lang` | Linguagens conferidas, separadas por vírgula; sem a opção, as que o repositório tem |
| `--format` | `text` (padrão) para quem lê e `json` para o CI |
| `--fix` | Aplica só os formatadores (`ruff format`, `clang-format`, `shfmt`, `cargo fmt`, `dart format`) e confere de novo |
| `--list` | Mostra as linguagens detectadas, as ferramentas de cada uma e as que faltam na imagem, sem rodar nenhuma |

Não precisa de `--config`. O repositório tem de ser um repositório git, porque os arquivos vêm de `git ls-files`. Se o git não consegue listá-los, por exemplo num contêiner onde o dono da pasta é outro usuário e falta `git config --global --add safe.directory <pasta>`, ou se ele não lista nenhum arquivo, o comando sai com `2` e diz o motivo, em vez de passar sem verificar nada.

| Código de saída | Significa |
| :--- | :--- |
| 0 | Nenhuma violação |
| 1 | Há violações |
| 2 | Uso errado, configuração local diferente da de referência, linguagem desconhecida ou pasta sem `.git` |
| 3 | Falta uma ferramenta na imagem; o comando diz qual e não roda nenhuma |

O código 3 vale só para uma linguagem que o repositório tem. Uma linguagem ausente não exige a ferramenta.

## 2. Linguagens e ferramentas

A detecção usa os arquivos versionados e deixa de fora os submódulos, as pastas ocultas (menos a `.github`, cujos scripts e documentos são conferidos como os demais), `vendor`, `node_modules`, `build`, `sim_build`, `third_party` e os caminhos que a seção `tree.guides.exclude` do `paths.yaml` nomeia (arquivos gerados e cópias de outros projetos).

| Linguagem | Arquivos | Ferramentas |
| :--- | :--- | :--- |
| Python | `*.py` | `ruff check`, `ruff format --check`, `pycodestyle`, `pydocstyle`, `pylint`, `pyright`, `pyrefly`, `deptry`, `complexipy`, `codeclone`, `semgrep`, `uv audit` |
| VHDL | `*.vhd` | VSG com as regras do `check-vhdl-style`, chamado dentro do processo |
| C e C++ | `*.c`, `*.h`, `*.cpp`, `*.hpp`, `*.cc` | `clang-format --dry-run --Werror`, `clang-tidy` (`-std=gnu23` para C e `-std=gnu++23` para C++) |
| Rust | `*.rs` | `cargo fmt --check`, `cargo clippy -D warnings`, `cargo audit`, `cargo deny check`; `rustfmt --check` quando não há `Cargo.toml` |
| Bash | `*.sh` | `shellcheck`, `shfmt`, limite de 100 linhas, `#!/bin/bash`, 80 colunas e `[[ ... ]]` |
| Dockerfile | `Dockerfile*` | `hadolint` |
| Markdown | `*.md` | `markdown_style` (ver [markdown_style](markdown_style.md)), dentro do processo |
| Dart e Flutter | `*.dart`, `pubspec.yaml` | `dart format -o none --set-exit-if-changed`, `dart analyze --fatal-infos` |

O `pytest` e as provas formais não entram, porque são testes do repositório e ficam nos jobs do CI.

Três ferramentas de Python só rodam quando o repositório tem o arquivo que elas leem: o `deptry` precisa do `pyproject.toml`, o `codeclone` do `codeclone.baseline.json` e o `uv audit` do `uv.lock`.

O `cargo` precisa de um manifesto. Um repositório sem nenhum `Cargo.toml`, fora submódulos e `vendor`, tem apenas a formatação dos arquivos `.rs` conferida. Com um `Cargo.toml` só numa subpasta, os comandos do `cargo` rodam na raiz e falham.

Um `pyproject.toml` que não é TOML válido termina o comando com o código 2.

O `semgrep`, o `uv audit`, o `cargo audit` e o `cargo deny` precisam de rede. Sem rede o comando falha, com a mensagem `needs the network` na violação, e nunca pula a ferramenta com um aviso.

O limite de 100 linhas do Bash conta as linhas do script depois de formatá-lo com o `shfmt`, não as do arquivo como está escrito.

A verificação `bash-style` cobre três regras do guia de Bash que o `shellcheck` e o `shfmt` não olham. Ela lê o arquivo como está escrito e não tem exceções, nem para bibliotecas que só são carregadas com `source`.

| Código | Regra |
| :--- | :--- |
| `shebang` | A primeira linha é exatamente `#!/bin/bash` |
| `line-length` | Nenhuma linha passa de 80 caracteres |
| `double-bracket` | Os testes usam `[[ ... ]]`, nunca `[ ... ]` nem `test`. O script é analisado pelo `shfmt`, então um colchete em comentário, texto ou here-document não conta |

Um script que o `shfmt` não consegue analisar recebe o código `parse`.

O `dart analyze` roda em cada pasta que tem um `pubspec.yaml`. Um pacote com `analysis_options.yaml` próprio é analisado no lugar. Sem esse arquivo, o comando copia o repositório para uma pasta temporária, coloca ali o arquivo de referência (`dart` ou, quando o pubspec depende do SDK do Flutter, `flutter`) e analisa a cópia, sem escrever nada na árvore do usuário. Os caminhos dos achados apontam para os arquivos originais.

A cópia deixa de fora o `.git`, o `node_modules`, a pasta `build` de um pacote e o cache das pastas `.dart_tool`, das quais ficam os arquivos soltos e o `flutter_gen`. Um link para dentro do repositório é refeito na cópia. Um link para fora não é seguido, e um import que dependa dele é relatado como não resolvido. Um caminho relativo do `package_config.json` que sai do repositório vira absoluto, para as dependências locais continuarem a ser lidas.

## 3. Configuração

A configuração vem de `referencias/<linguagem>/` do `.github`. O comando procura a pasta em `$ORG_GUIDES_DIR` e, sem ela, em `/opt/org-guides`, que o Infra grava nas imagens. Se nenhuma existe, usa a cópia que o próprio pacote traz em `src/riscv_tools/guides/packaged/` e avisa no `stderr`. Uma ferramenta recebe o arquivo da pasta pelo argumento próprio dela (`--config`, `--rcfile`, `--style=file:` e semelhantes). O `pyright` e o `pyrefly` leem um arquivo gerado numa pasta temporária, que parte do de referência e leva os caminhos do repositório. Os dois rodam em `strict`, como o arquivo de referência manda. O VSG lê o `vsg.yaml` e o `vsg-board.yaml` de `referencias/vhdl/` e, quando a pasta não os tem, os do módulo [vhdl_style](vhdl_style.md). Ele confere todo `.vhd` que os guias cobrem, em qualquer pasta, menos os de `tree.vhdl_style.exclude`, enquanto o `check-vhdl-style` olha só `src/` e `tests/vhdl/`. Os arquivos que o `tree.guides.exclude` tira não aparecem no relatório, e cada violação sai com arquivo, linha e regra. A verificação roda só as regras que o portão exige, como o `check-vhdl-style` sem `--full`, de modo que o que o `vsg.yaml` deixa fora do portão não é conferido aqui (o `check-vhdl-style --full` aplica todas as regras do arquivo).

O `shfmt` recebe as opções que o `.editorconfig` de referência descreve (`-i 2 -ln bash -ci -bn`).

No `[tool.ruff]`, o repositório também declara `src` e o `exclude` de `[tool.ruff.format]`, que são caminhos.

### 3.1. O que o repositório acrescenta

O repositório não substitui a configuração de referência. O que é dele fica em três lugares.

| Lugar | O que pode conter |
| :--- | :--- |
| `pyproject.toml` | Os caminhos e as exceções por arquivo. Do `ruff`, o `per-file-ignores` e as exclusões; do `pyright`, `extraPaths`, `stubPath`, `venvPath`, `venv` e `exclude`; do `pyrefly`, `search-path`, `project-includes` e `project-excludes`; do `pylint`, `ignore` e `source-roots`; do `complexipy`, `paths` e `exclude`; do `deptry`, tudo o que declara caminhos, pacotes e exceções por módulo, menos o `ignore`. Os caminhos do `pyrefly` e do `complexipy` filtram os arquivos antes da chamada, e uma ferramenta sem arquivo depois do filtro não roda |
| `paths.yaml`, `tree.guides.exclude` | Globs dos arquivos que nenhum guia confere; o `semgrep`, que varre a pasta, recebe cada um como `--exclude`, e o `deptry` como `--extend-exclude`, somado ao do `pyproject.toml`. O `codeclone` não tem essa opção e roda sobre uma cópia dos arquivos Python sem os excluídos |
| `paths.yaml`, `tree.guides.arguments` | Argumentos que se acrescentam à linha de comando de uma ferramenta, por nome (`pylint`, `clang-tidy`, `vsg`), na conferência e no `--fix`. O `markdown-style`, o `bash-length` e o `bash-style` não têm linha de comando, e um argumento para eles dá o código 2 (o `bash-length` usa os do `shfmt`) |

Qualquer outra chave de uma dessas tabelas, como `select`, `line-length` ou `max-complexity-allowed`, é uma regra que o guia já define, e o comando termina com o código 2 e diz qual chave é. O mesmo vale para um `ruff.toml`, um `.clang-format`, um `.hadolint.yaml` ou outro arquivo de configuração do repositório que difira do de referência. Um arquivo igual ao de referência é aceito, e a regra vale também para `vsg.yaml` e `vsg-board.yaml`.

## 4. Relatório

Cada violação é uma linha `<ferramenta>: <arquivo>:<linha>: <código> <mensagem>`, e no fim vem a contagem por linguagem e ferramenta. A saída de uma ferramenta que nenhum leitor entende é guardada como uma violação sem arquivo, com o código `exit` e as últimas linhas do que ela imprimiu.

Com `--format json`, o relatório é o único texto impresso, um objeto com os campos abaixo.

| Campo | Conteúdo |
| :--- | :--- |
| `status` | O código de saída |
| `guides` | A pasta de onde veio a configuração |
| `packaged` | `true` quando foi a cópia do pacote |
| `tools` | As ferramentas de cada linguagem do repositório |
| `problems` | Por que a execução não começou (código 2) ou as ferramentas que faltam (código 3) |
| `summary` | A contagem de cada `linguagem/ferramenta` com violações |
| `violations` | Uma lista com `tool`, `language`, `path`, `line`, `code` e `message` |

## 5. Testes

| Teste | O que verifica |
| :--- | :--- |
| `tests/test_guides_parsers.py` | Cada leitor de saída (`ruff`, `pyright`, `pyrefly`, `pydocstyle`, `shellcheck`, `hadolint`, `dart`, `cargo` e o formato `caminho:linha`) devolve os achados de uma saída fixa |
| `tests/test_guides_adapters.py` | Cada linguagem monta a linha de comando com a configuração de referência, o padrão (`gnu23`, `gnu++23`) e o que o repositório acrescenta; só os formatadores têm `--fix` |
| `tests/test_guides_core.py::test_a_missing_tool_is_status_3_and_is_named` | Uma ferramenta ausente dá o código 3 e é nomeada |
| `tests/test_guides_core.py::test_violations_are_status_1_and_clean_is_status_0` | O resultado das ferramentas decide o código 0 ou 1 |
| `tests/test_guides_core.py::test_a_local_copy_that_differs_from_the_guide_is_refused` | Uma cópia local diferente da de referência dá o código 2 |
| `tests/test_guides_core.py::test_a_git_that_cannot_list_is_a_wrong_use` | Um git que recusa a pasta dá o código 2 com o motivo |
| `tests/test_guides_core.py::test_a_repository_with_no_tracked_file_is_a_wrong_use` | Um repositório sem arquivo rastreado dá o código 2 |
| `tests/test_guides_adapters.py::test_pyrefly_skips_the_files_its_exclusions_name` | O `project-excludes` tira os arquivos da linha do `pyrefly` |
| `tests/test_guides_core.py::test_a_rule_set_in_pyproject_is_refused` | Uma regra própria no `pyproject.toml` dá o código 2 |
| `tests/test_guides_core.py::test_a_script_longer_than_the_limit_is_reported` | O limite do Bash conta depois do `shfmt` |
| `tests/test_guides_adapters.py::test_bash_style_follows_the_rules_of_the_guide` | A primeira linha, a largura e os testes com colchete duplo |
| `tests/test_guides_adapters.py::test_dart_analyze_reads_a_copy_and_leaves_the_tree_alone` | A análise não escreve na árvore, não segue link para fora e aponta para os originais |
| `tests/test_guides_adapters.py::test_dart_analyze_uses_the_options_of_the_package_in_place` | Um pacote com opções próprias é analisado no lugar |
| `tests/test_guides_core.py::test_fix_runs_the_formatter_before_checking` | `--fix` roda o formatador e confere de novo |
| `tests/test_guides_core.py::test_the_command_prints_json_and_exits_with_the_status` | `--format json` escreve o relatório e sai com o código |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
