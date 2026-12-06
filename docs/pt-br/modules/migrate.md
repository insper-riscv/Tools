# `migrate`

Leva um projeto de uma placa para outra. O resultado é um projeto novo em outra pasta; o original não é escrito.

## 1. Comando

```bash
riscv-tools project migrate --dir <projeto> --board <placa> --to <pasta> [--base DIR] [--dry-run]
```

| Opção | Efeito |
| :--- | :--- |
| `--dir` | Pasta do projeto original, com o `project.yaml` |
| `--board` | Placa do catálogo para o projeto novo |
| `--to` | Pasta do projeto novo, que não pode existir nem tocar a do original |
| `--base` | Cópia local da base de que o projeto novo parte (padrão do `base`) |
| `--dry-run` | Faz o relatório numa pasta temporária e não deixa nada |

A resposta é um documento JSON no envelope do [app_api](app_api.md), com o comando `project.migrate`. Só um projeto de placa sobre a base `Platform` é aceito.

## 2. O que é levado

As regras vêm do `board.yaml` das duas placas e dos padrões da placa nova na base.

| Item | Regra |
| :--- | :--- |
| Núcleo e extensões | Vão como estão |
| Aplicações | `software/<linguagem>` e o `rv32.toml` da raiz, sem as saídas de compilação; o `project.config` passa a apontar a plataforma nova |
| Programas | A pasta `tests/` do espaço de trabalho e as que `paths.c_dir` e `paths.asm_dir` nomearem; um arquivo que o projeto novo já tem com outro conteúdo é mantido, e o do original fica ao lado com o sufixo `.original` |
| Arquivos da pessoa | Os da pasta do projeto e os postos na pasta da plataforma |
| `config.yaml` | O que o `new-project` escreveria na placa nova, mais o que a pessoa mudou |
| Memórias | O mesmo tipo e tamanho quando a placa tem o chip e ele comporta |
| Periféricos | Os que a placa nova tem, nos pinos padrão dela |
| Endereços, bancas, `address_bits` e console | Mantidos enquanto valem |

Os endereços que decorrem das memórias (as palavras do hospedeiro, a entrada do boot e as bancas) são derivados como no `platform apply`.

## 3. Pendências

O que não pode ser levado vira uma pendência. A plataforma nova recebe um valor que a placa aceita, e nenhum tamanho é cortado sem pendência.

| Código | Quando |
| :--- | :--- |
| `memory_type` | A placa não tem o chip da memória |
| `memory_size`, `sdram_split` | O tamanho ou a divisão da SDRAM não cabe |
| `memory_grow` | O chip novo é maior que o antigo, que era usado inteiro |
| `peripheral_missing` | A placa não tem o periférico, que sai da plataforma |
| `peripheral_pins` | A pessoa tinha escolhido os pinos |
| `peripheral_width`, `peripheral_variant`, `peripheral_omitted` | O periférico muda com os pinos da placa |
| `console`, `clock`, `clock_check`, `clock_mem`, `clock_tuning` | O console ou um relógio não vale na placa |
| `video_mode`, `video_missing`, `video_bits`, `video_framebuffer`, `io_missing` | O vídeo ou um papel de E/S não vale na placa |
| `app_config`, `app_cable`, `app_drivers` | Uma aplicação precisa de conferência |
| `config_custom`, `config_board`, `boot_memory`, `platform_files` | Um arquivo mudado pela pessoa |
| `program_conflict` | Um programa do original difere de um arquivo que o projeto novo já tem |
| `modules_changed`, `base_version`, `workspace_files`, `components`, `top` | O que do espaço de trabalho original não vai |
| `check` | Um erro da conferência que a migração não sabe resolver |

Cada pendência tem `id`, `code`, `severity`, `blocking`, `path` (no documento da plataforma, ou `null`), `message` e `options`. Cada opção tem `id`, `label`, `changes` (as operações do `platform apply`; vazio mantém o que o projeto tem, e `null` pede a edição do documento) e `value` (o bloco de onde a edição parte).

A opção `wire`, que liga um periférico a pinos livres, só aparece quando este Tools aceita `pins` num periférico.

## 4. Como as pendências são resolvidas

As pendências ficam em `migration.yaml`, ao lado do `platform.yaml`. Enquanto houver uma de severidade `error`:

1. `platform check` não passa;
2. `board generate` e a compilação do Quartus recusam o projeto;
3. a migração e o `platform apply --generate` não geram o projeto Quartus.

O `platform apply` resolve uma pendência quando o pedido a cita em `resolve` ou quando uma das mudanças escreve o `path` dela. Os arquivos do mapa de memória são gerados na migração, porque a conferência os compara.

## 5. Testes

| Teste | O que verifica |
| :--- | :--- |
| `tests/test_migrate.py` | O original intacto, as pendências de memória, periférico, console e vídeo, os arquivos levados, o `--dry-run`, as recusas, o `apply` das pendências, o bloqueio da geração e os programas levados |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
