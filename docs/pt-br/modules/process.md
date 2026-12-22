# `process`

O único lugar do pacote que inicia um subprocesso. Todo programa da toolchain (GHDL, GCC, Spike, Quartus, git e os demais) roda por `Tool`, de modo que as regras abaixo valem para todos, e a única exceção à regra `S603` do Ruff é o arquivo deste módulo.

## 1. Garantias

| Garantia | O que acontece se não valer |
| :--- | :--- |
| O programa entra pelo nome, e o nome casa com a lista que o chamador permite (`KNOWN_TOOLS` por padrão). | A execução é recusada. |
| O nome é resolvido para um caminho absoluto com `shutil.which`, então o programa que roda é o que foi conferido. | Um caminho relativo, um caminho com `..`, um nome vazio ou um programa que não está lá é recusado. |
| Nenhum shell lê o comando. | `shell=True` e `executable=` são recusados. |
| Um argumento é um `str` ou `Path` não vazio e sem NUL. | A execução é recusada; `allow_empty=True` na `Tool` aceita um vazio. |
| Um argumento que vem de uma configuração ou de fora entra em `External`, e um que começa com `-` é recusado. | Com `External(valores, dashdash=True)` os valores vão depois de um `--` e podem começar com `-`. |
| O timeout é um argumento nomeado obrigatório (`NO_LIMIT` diz de propósito que não há). | Uma execução que passa dele é morta e falha por tempo esgotado. |
| O programa resolvido fica numa pasta confiável: as do sistema (`/usr`, `/bin`, `/sbin`, `/opt`, `/snap`), as do Python em uso, `~/.local/bin`, `~/.cargo/bin`, as entradas absolutas do `PATH` e as de `RISCV_TOOLS_TRUSTED_DIRS` (lista separada por `:`). | Um caminho absoluto fora delas, ou achado por uma entrada relativa do `PATH`, é recusado mesmo com o nome permitido. |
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

| Comportamento verificado |
| :--- |
| Um nome fora da lista. |
| Um nome relativo ou vazio. |
| Um programa que o `which` não acha. |
| O caminho absoluto. |
| O nome-base de um caminho absoluto. |
| NUL, vazio e tipo errado. |
| O `allow_empty`. |
| Sem shell, e `;`, `$(...)` e crases ficam como texto. |
| O timeout obrigatório e a morte do processo. |
| O `NO_LIMIT`. |
| O ambiente limpo. |
| O `env=`. |
| A lista de permissão do ambiente e a de segredos. |
| Um programa fora das pastas confiáveis. |
| Uma entrada relativa do `PATH`. |
| Valores externos e um `-` no início. |
| O `dashdash`. |
| O resultado e o `check`. |
| O `start_tool`. |
| O `allow_only`. |
| Os caracteres de glob do nome escolhido não permitem outro programa. |
| Um caminho com `..`. |
| Quem acrescenta variáveis (scripts Tcl, display, consultas do `git` e `check-guides`) parte do ambiente limpo. |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
