# `process`

O único lugar do pacote que inicia um subprocesso. Todo programa da toolchain (GHDL, GCC, Spike, Quartus, git e os demais) roda por `Tool`, de modo que as regras abaixo valem para todos, e a única exceção à regra `S603` do Ruff é o arquivo deste módulo.

## 1. Garantias

| Garantia | O que acontece se não valer |
| :--- | :--- |
| O programa entra pelo nome, e o nome casa com a lista que o chamador permite (`KNOWN_TOOLS` por padrão). | `ToolRefusedError`. |
| O nome é resolvido para um caminho absoluto com `shutil.which`, então o programa que roda é o que foi conferido. | Um caminho relativo, um caminho com `..`, um nome vazio ou um programa que não está lá levanta `ToolRefusedError`. |
| Nenhum shell lê o comando. | `shell=True` e `executable=` levantam `ToolRefusedError`. |
| Um argumento é um `str` ou `Path` não vazio e sem NUL. | `ToolRefusedError`; `allow_empty=True` na `Tool` aceita um vazio. |
| Um argumento que vem de uma configuração ou de fora entra em `External`, e um que começa com `-` é recusado. | Com `External(valores, dashdash=True)` os valores vão depois de um `--` e podem começar com `-`. |
| O timeout é um argumento nomeado obrigatório (`NO_LIMIT` diz de propósito que não há). | Uma execução que passa dele é morta e levanta `ToolTimeoutError`. |
| O programa resolvido fica numa pasta confiável: as do sistema (`/usr`, `/bin`, `/sbin`, `/opt`, `/snap`), as do Python em uso, `~/.local/bin`, `~/.cargo/bin`, as entradas absolutas do `PATH` e as de `RISCV_TOOLS_TRUSTED_DIRS` (lista separada por `:`). | Um caminho absoluto fora delas, ou achado por uma entrada relativa do `PATH`, levanta `ToolRefusedError` mesmo com o nome permitido. |
| O ambiente é só o que a toolchain precisa (sessão, idioma, terminal, display, Docker, Quartus, RISC-V, Rust, `uv`, proxy e certificados), e dele sai o que parece segredo (`*TOKEN*`, `*SECRET*`, `*PASSWORD*`, `*KEY*`, `*CREDENTIAL*`, `*AUTH*`, `NETRC`, `GH_*`, `SSH_*`). | Uma variável fora da lista não chega ao filho; `env=` substitui o ambiente por inteiro. |

## 2. Uso

```python
from riscv_tools.process import QUICK, External, run_tool

done = run_tool(
    ["git", "clone", "--quiet", "--depth", "1"],
    external=External((source, target), dashdash=True),
    check=True,
    timeout=QUICK,
)
```

`run_tool(argv, timeout=..., allowed=...)` e `start_tool(argv, allowed=...)` recebem o comando inteiro, e `Tool(nome, allowed).run(args, timeout=...)` e `.popen(args)` o programa separado dos argumentos. O resultado é o `subprocess.CompletedProcess` do `subprocess.run`.

O `allowed` recebe padrões do `fnmatch`. Um programa que uma configuração ou uma pessoa escolheu (o compilador, o `nm` da toolchain, o comando do `board lock`) é permitido pelo próprio nome com `allow_only(programa)`, que escapa os caracteres de glob do nome. Quem precisa acrescentar variáveis passa `env={**clean_environment(), ...}`.

O nome que chega a `allow_only` vem do `config.yaml` do projeto ou da linha de comando, e por isso o `config.yaml` é entrada confiável: quem o escreve já escolhe o compilador e os programas que o pacote roda. A conferência da pasta confiável impede que um caminho absoluto de outro lugar passe apenas por ter o nome certo.

## 3. Testes

| Teste | O que verifica |
| :--- | :--- |
| `tests/test_process.py::test_a_name_outside_the_list_is_refused` | Um nome fora da lista. |
| `tests/test_process.py::test_a_relative_or_empty_name_is_refused` | Um nome relativo ou vazio. |
| `tests/test_process.py::test_a_program_that_is_not_there_is_refused` | Um programa que o `which` não acha. |
| `tests/test_process.py::test_the_program_is_resolved_to_an_absolute_path` | O caminho absoluto. |
| `tests/test_process.py::test_an_absolute_path_needs_an_allowed_name` | O nome-base de um caminho absoluto. |
| `tests/test_process.py::test_a_nul_an_empty_and_a_wrong_type_are_refused` | NUL, vazio e tipo errado. |
| `tests/test_process.py::test_an_empty_argument_can_be_allowed` | O `allow_empty`. |
| `tests/test_process.py::test_a_shell_is_refused_and_metacharacters_stay_text` | Sem shell, e `;`, `$(...)` e crases ficam como texto. |
| `tests/test_process.py::test_the_timeout_is_required_and_kills_the_program` | O timeout obrigatório e a morte do processo. |
| `tests/test_process.py::test_no_limit_is_a_choice_that_runs_to_the_end` | O `NO_LIMIT`. |
| `tests/test_process.py::test_the_secrets_do_not_reach_the_program` | O ambiente limpo. |
| `tests/test_process.py::test_an_explicit_environment_replaces_everything` | O `env=`. |
| `tests/test_process.py::test_only_the_variables_the_tools_need_are_passed` | A lista de permissão do ambiente e a de segredos. |
| `tests/test_process.py::test_a_program_outside_the_trusted_directories_is_refused` | Um programa fora das pastas confiáveis. |
| `tests/test_process.py::test_a_relative_path_entry_does_not_make_a_program_trusted` | Uma entrada relativa do `PATH`. |
| `tests/test_process.py::test_an_external_value_that_starts_with_a_dash_is_refused` | Valores externos e um `-` no início. |
| `tests/test_process.py::test_an_external_value_goes_after_a_double_dash_when_asked` | O `dashdash`. |
| `tests/test_process.py::test_the_result_is_typed_and_check_raises` | O resultado e o `check`. |
| `tests/test_process.py::test_start_tool_gives_a_process_that_can_be_waited_on` | O `start_tool`. |
| `tests/test_process.py::test_allow_only_names_the_program_that_was_chosen` | O `allow_only`. |
| `tests/test_process.py::test_allow_only_takes_the_name_literally` | Os caracteres de glob do nome escolhido não permitem outro programa. |
| `tests/test_process.py::test_a_path_that_climbs_with_dot_dot_is_refused` | Um caminho com `..`. |
| `tests/test_child_environment.py` | Quem acrescenta variáveis (scripts Tcl, display, consultas do `git` e `check-guides`) parte do ambiente limpo. |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
