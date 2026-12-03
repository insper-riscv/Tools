# `app_api`

A interface JSON que o PlatformApp usa. O app coleta escolhas e o Tools valida, deriva e escreve, de modo que o app não guarda nenhuma regra da plataforma.

## 1. Regras comuns

| Item | Regra |
| :--- | :--- |
| Saída | Um documento JSON em `stdout`; o que os passos imprimem vai para `stderr` |
| Código de saída | `0` com `ok` verdadeiro, `1` com `ok` falso, `2` com a linha de comando inválida |
| Envelope | `schema_version` 1, `command`, `tools_version`, `ok`, `data`, `problems` e, na falha, `error` com `code` e `message` |
| Achado | `severity` (`error`, `warning` ou `note`), `code`, `message` e `path` no documento da plataforma |
| `error.code` | `invalid_request`, `unsupported_schema`, `invalid_spec`, `invalid_platform`, `check_failed`, `generation_failed`, `git_failed`, `base_missing`, `exists`, `not_found` ou `stale_revision` |
| Endereços | Como no arquivo, em texto `0x`; campos `*_bytes` são números |

## 2. Comandos

| Comando | Efeito |
| :--- | :--- |
| `describe [--base DIR] [--board PLACA]` | Placas, alvos, limites, perfis, periféricos e tipos de campo da base local, ou do projeto de `--root`; `--board` acrescenta os pinos e as notas |
| `base status [--base DIR] [--no-remote]` | Commits da cópia local e se há versão nova |
| `base fetch [--base DIR] [--source URL]` | Baixa uma cópia local nova |
| `base update [--base DIR]` | Baixa ao lado e troca no fim, de modo que uma falha mantém a cópia anterior |
| `new-project --spec ARQUIVO` | Cria o projeto de um documento de escolhas ([new_project.md](new_project.md)) |
| `platform show --platform ARQUIVO` | O documento da plataforma, a revisão e o que ela resolve |
| `platform check --platform ARQUIVO` | Mapa, regras da placa e topo gerado em memória |
| `platform apply --platform ARQUIVO --changes ARQUIVO [--dry-run] [--generate]` | Muda a plataforma mantendo os comentários |
| `asic generate\|check --platform ARQUIVO` | Os arquivos e a conferência da netlist de uma plataforma ASIC ([asic.md](asic.md)) |

A pasta da cópia local é `--base`, senão `RISCV_TOOLS_BASE`, senão `riscv-tools/base` na pasta de cache do usuário.

### 2.1. O documento de `new-project --spec`

Um campo desconhecido é recusado, e `null` vale como ausente.

| Campo | Valor |
| :--- | :--- |
| `schema_version`, `name`, `target` | Obrigatórios; `target` é `fpga`, `simulation` ou `asic` |
| `board` | Placa do catálogo |
| `software`, `generate` | Booleanos, padrão `true` |
| `console` | `jtag` ou `pinos` |
| `profile` | Perfil do núcleo |
| `rom`, `ram` | Número de bytes ou texto como `"64K"` |
| `icache_bits`, `dcache_bits` | Inteiros; `0` desliga a cache |
| `peripherals` | Lista de nomes, sem repetição |

## 3. `platform apply`

O pedido tem `schema_version`, `changes`, e opcionalmente `revision` e `derive`.

| Operação | Efeito |
| :--- | :--- |
| `set` | Escreve `value` no caminho, criando os mapas que faltam |
| `delete` | Apaga o que está no caminho |
| `rename` | Troca a chave por `to` sem mudar a posição |

Um bloco de periférico com `base` igual a `auto` recebe uma janela livre e alinhada.

Com `derive`, o que decorre das mudanças é atualizado, salvo o que o próprio pedido escreveu.

| Mudança | Atualiza |
| :--- | :--- |
| Base ou tamanho da RAM | As palavras `reserved` |
| Base ou tamanho da FLASH | `boot.entry` e as bancas |
| Tipo da RAM | O relógio `mem` e a base do `config.yaml` |
| CLINT, PLIC, UART, CSRs ou console | As extensões de interrupção e a seção `interrupts` |
| Vídeo entra ou sai | `io.video` |
| Console | O `stdio.c` do `config.yaml` |
| Topo da placa | Os `requires` do componente em `paths.yaml` |

O resultado é conferido antes de gravar. Com erro nada é gravado, e os achados vão na resposta. Os arquivos do projeto (`paths.yaml` e `config.yaml`) só são mexidos nas plataformas criadas pelo `new-project`. Uma plataforma de placa sem o periférico `UART` é um erro, porque o topo não elabora sem a UART do console.

## 4. Testes

| Teste | O que verifica |
| :--- | :--- |
| `tests/test_app_api.py` | Edição com comentários, derivações, gravação, revisão, cópia local, documentos de `describe` e as recusas |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
