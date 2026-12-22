# Registro de Mudanças

Todas as mudanças relevantes de cada versão do `riscv-tools`. O formato segue o [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e as versões seguem o [Versionamento Semântico](https://semver.org/lang/pt-BR/).

## 1. Não lançado

Mudanças já integradas à `main` que ainda não têm versão publicada entram aqui, no pull request que as faz.

## 2. 2.13.2 (2026-12-22)

Tipa a API do compilador e passa as opções por parâmetro, em seguida às mudanças da 2.13.1.

### 2.1. Alterado

- O compilador, o `c_to_asm`, a memória de boot e as bibliotecas sob demanda recebem as seções `toolchain` e `isa` tipadas (`ToolchainConfig` e `IsaSection`), e a memória de boot recebe os caminhos tipados, no lugar de mapas lidos por chave.
- As opções `--profile`, `--memory`, `--board`, `--board-id` e `--cable` deixam de viver numa `ContextVar`: a linha de comando monta o objeto e o passa, por parâmetro, à leitura da configuração e da plataforma, que o carregam; a escolha da placa o recebe como parâmetro. Os setters e o estado global saem.
- A leitura de uma sub-tabela de um mapa de YAML passa a um só ponto (`mapping_access`), no lugar de um `cast` repetido em 27 módulos.
- As tabelas de testes dos documentos de módulo viram listas do que se verifica, sem nomes de arquivo de teste.

## 3. 2.13.1 (2026-12-22)

A versão reúne as mudanças dos Issues #292 a #297 de auditoria, feitas em pull requests separados e trazidas por um pull request único.

### 3.1. Adicionado

- O job `CI: Gate` roda sempre e falha se o `CI: Reuse` falhar ou se um job foi pulado sem reaproveitamento válido; passa a ser o check exigido pelo ruleset.
- O `release` só roda com o `ci` verde no commit (inclusive na execução manual), publica o `SHA256SUMS` e atesta a proveniência do wheel e do sdist; o `.github/dependabot.yml` acompanha as actions, os pacotes `uv` e o `Dockerfile`.
- A ordem das extensões nomeadas no `isa_string` segue a seção de nomenclatura da especificação (as `Z` por categoria e em ordem alfabética, depois as `S`), e o `config_pkg` gerado concorda com o do Common-Components.
- Os testes afirmam com `assert` no lugar dos `check_*` de `tests/support.py`, com `S101` e `PLR2004` liberadas em `tests/` pelo `per-file-ignores`, e o pytest passa a mostrar os valores comparados; o CI publica o relatório de cobertura como artefato.
- Esquema tipado do `config.yaml` (`config_schema`), com dataclasses e erro que nomeia o arquivo, a linha e a chave.
- Opções globais `-v` e `-q`, com diagnóstico pelo `logging` na saída de erro (`log_setup`); o que o comando imprime como resultado não muda.

### 3.2. Alterado

- As opções `--profile`, `--memory`, `--board`, `--board-id` e `--cable` ficam num objeto único (`run_overrides`), no lugar de uma lista de um elemento em cada módulo.
- O pacote `memory_map` guarda só o mapa. Memórias e caches (`memory_choice`), núcleo (`core_map`), interrupções (`interrupt_map`), relógio da SDRAM (`sdram_clock`), C++ e FreeRTOS (`runtime_map`) e o `config_pkg` (`config_package`) viraram pacotes, com páginas de documentação próprias.
- Os arquivos `top_generator/core.py`, `board_ports/core.py`, `memory_choice/memory.py` e `config_package/config_pkg.py` foram divididos para ficar longe do limite de linhas.
- Os comandos leem `memory`, `paths`, `toolchain`, `isa`, `emulator` e `run_log` por dataclasses tipadas (`config_views`), em que uma chave exigida que falta é nomeada com a seção.
- A plataforma lida carrega as opções `--profile` e `--memory`, e a escolha da placa recebe `--board`, `--board-id` e `--cable` como parâmetro; só a fronteira da linha de comando guarda o objeto das opções, e os setters globais saíram.
- O `CODEOWNERS` passa a ter o time `@insper-riscv/maintainers` como dono, no lugar de usuários.

## 4. 2.12.9 (2026-12-21)

A versão reúne as mudanças das versões de trabalho 2.12.3 a 2.12.8, feitas em pull requests separados e trazidas por um pull request único.

### 4.1. Adicionado

- `SECURITY.md`, `CODEOWNERS`, `CHANGELOG.md` e a página de publicação de versão.
- `version` e `date-released` no `CITATION.cff`.
- Referência de opções por comando gerada do leitor de argumentos, com teste de conferência; páginas de instalação, arquitetura e solução de problemas.
- Cobertura de linha e de ramo medida, com mínimo de 90%, e `RISCV_TOOLS_REQUIRE_TOOLS`, que transforma o pulo por ferramenta ausente em falha.
- `config_section`, que nomeia a seção e a chave ausentes do `config.yaml`.

### 4.2. Alterado

- O `RVI20U32` exige só a base RV32I, como a especificação de perfis.
- O programa de terceiros só roda de pasta confiável (`RISCV_TOOLS_TRUSTED_DIRS` acrescenta pastas, por exemplo para um Quartus fora das pastas padrão) e os subprocessos recebem só o ambiente da toolchain, por lista de permissão.
- Os `check_*` dos testes mostram sempre os dois valores comparados.
- Documentação corrigida e sem nomes internos; comandos de ferramentas divididos e parâmetros mortos removidos.

### 4.3. Corrigido

- O padrão do nó de relógio do `.sdc` recusa metacaracteres de Tcl.
- A docstring do `ipxact extract` diz os dois status de saída.

## 5. 2.12.2 (2026-12-20)

### 5.1. Corrigido

- O `check_config` recusa a pilha de retorno do trace sem modo e a janela de tag fora da faixa.

## 6. 2.12.1 (2026-12-20)

### 6.1. Corrigido

- Achados da auditoria da 2.12.0 e das suspeitas de bug do #288.
- O tamanho do setor aparece no erro da memória de instruções do `new-project`.

### 6.2. Alterado

- Docstrings e comentários do pacote e dos testes em português, com linhas de até 72 colunas.
- Documentação corrigida onde descrevia o código de forma errada (compilação, simulação, placa, verificação, plataforma e geradores).

## 7. 2.12.0 (2026-12-20)

As mudanças desta versão estão nas [notas do release](https://github.com/insper-riscv/Tools/releases/tag/v2.12.0). As versões anteriores têm as notas em [Releases](https://github.com/insper-riscv/Tools/releases).

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](LICENSE).
