# `calibration`

Mede a área dos perfis de uma família com o comando de compilação do projeto e ajusta os coeficientes do estimador de `fit_estimate`. O módulo não sintetiza por conta própria. Num projeto escrito à mão roda o script que a lista de perfis indica em `project.synth`; num projeto de placa (`project.board` na lista de perfis) escreve o projeto com `board generate` e roda o `compile.tcl` único do `program`, só até a síntese (`quartus_map`) ou, com `--stop-after fit`, também até o ajuste.

## 1. Medida de um perfil

Para cada perfil da lista o laço executa, nesta ordem:

1. copia o projeto para uma pasta de trabalho (o projeto original nunca muda);
2. escreve o perfil no `platform.yaml` da cópia (perfil, `extras`, tamanhos das caches) e regenera o pacote do mapa de memória com `generate-memory-map`;
3. completa o pacote com as constantes das interrupções que o topo ainda lê quando o perfil não tem interrupções;
4. com `project.board`, escreve o projeto da placa com `riscv-tools --board <placa> board generate`, de modo que o pacote do mapa de memória da cópia entra no `.qsf` como fonte (as fontes vêm do campo `top` da plataforma, ou de `project.targets` da lista de perfis, que vira `--target`);
5. calcula o hash das fontes que o Quartus lê (as do `.qsf` e o `platform.yaml`);
6. toma o travamento da máquina (`quartus-<máquina>.lock` na pasta temporária do sistema, `/tmp` ou a de `TMPDIR`, o mesmo das outras trilhas; um link ou um arquivo que não é comum no lugar dele é recusado) e roda `quartus_sh -t <script> <semente> <map|fit> [GENERIC=valor ...]`, em que o script é o do projeto ou o `compile.tcl` de `program --stop-after`, com limite de 3600 s por compilação;
7. lê o `*.map.rpt` e o `*.map.summary` (e, com `fit`, o `*.fit.rpt` e o `*.fit.summary`) e grava um registro YAML.

O nome do perfil começa por `rv32i`, `rv32e`, `rv64i` ou `rv64e`. Um perfil cujo registro já traz o mesmo hash, semente e generics é pulado, de modo que uma execução interrompida continua de onde parou.

## 2. Registro bruto

Um arquivo por perfil, em `Platform/boards/calibration/raw/<família>/<id>.yaml`. O `id` nomeia esse arquivo e a pasta de trabalho: só letras, dígitos, `_`, `.` e `-`, sem `..` e sem começar por `.` ou `-`, e nenhum dos dois pode sair da própria pasta ([`contained_path`](contained_path.md)).

| Campo | Conteúdo |
| :--- | :--- |
| `id`, `group`, `profile`, `extras`, `icache_kbit`, `dcache_kbit`, `generics`, `holdout` | o perfil medido |
| `seed` | semente passada ao script |
| `family`, `unit`, `device`, `measured_on`, `elapsed_s` | família, unidade de lógica, dispositivo, data e duração da medida |
| `tool` | versão do Quartus |
| `sources_hash` | SHA-256 dos caminhos e do conteúdo das fontes |
| `revisions` | commit do projeto e de cada submódulo (o do Core identifica o núcleo calibrado) |
| `added_constants` | constantes completadas no pacote |
| `command` | comando de compilação executado |
| `result` | lógica, registradores, bits de RAM em bloco, multiplicadores, PLLs e pinos da síntese |
| `fit_result` | os mesmos campos lidos do ajuste (só com `--stop-after fit`) |
| `entities` | hierarquia até o primeiro nível |

## 3. Ajuste

O modelo é linear nos coeficientes, e o ajuste é de mínimos quadrados sobre os perfis que não são de validação. Colunas que nenhuma combinação das anteriores separa ficam `null` (lista `unseparated`). Os termos que o topo fixo da placa carrega em toda medida entram em `fixed` com valor zero (a SDRAM, a memória de instruções, o display, a JTAG UART e o controlador de FLASH ficam dentro do termo do núcleo), e o termo de cada cache vale $c_0 = -s_{ref}\,c_1$, porque o tamanho de referência já está no núcleo.

O erro registrado traz o erro médio quadrático sobre os perfis do ajuste (`rms_pct`), o maior erro absoluto sobre os de validação (`max_pct`) e a razão entre o ajuste e a estimativa da síntese (`map_to_fit_ratio`). A razão é a média de `fit_result.logic` sobre `result.logic` dos registros que trazem `fit_result` (`fit_ratio_check`); sem nenhum, vale a faixa conhecida do perfil completo (`known_fit` da lista de perfis, usada na Cyclone V).

Um perfil marcado `outside: true` na lista de perfis foi medido, mas está fora do domínio linear do modelo (por exemplo uma cache que a síntese vira em registradores). Ele não entra no ajuste nem nos erros, e o resíduo dele fica na tabela com `outside` verdadeiro.

## 4. Verificação em outro dispositivo

A tabela de uma família é o ajuste de um dispositivo e de um topo. `calibrate verify` compara a tabela com os perfis medidos em outro dispositivo da mesma família (a lista de perfis traz o `board` dele). Cada perfil é comparado duas vezes: com a tabela como está (`error_pct`) e com o termo do núcleo deslocado pela diferença medida no perfil âncora (`anchored_error_pct`, padrão `p1_rv32i`), de modo que a parte do topo que muda de uma placa para a outra sai da conta e sobram os incrementos das extensões e das caches. O resultado traz o deslocamento (`shift`), o maior erro e o erro médio quadrático dos perfis que não são a âncora.

## 5. Funções

| Função | Faz |
| :--- | :--- |
| `load_profile_list(arquivo)` | lê a lista de perfis de uma família |
| `run_all(plano, configuração, ids)` | mede os perfis, um de cada vez |
| `measure(plano, perfil, configuração)` | mede um perfil e grava o registro |
| `machine_lock(arquivo)` | travamento exclusivo da máquina (`flock`) |
| `load_records(pasta)`, `fit_table(plano, registros)`, `write_table(conteúdo, arquivo)` | ajusta e grava a tabela de calibração |
| `verify_table(plano, tabela, registros, âncora)` | compara a tabela com os registros de outro dispositivo |
| `fit_ratio_check(plano, registros)` | razão ajuste sobre síntese medida nos registros com `fit_result` |

Os dados do plano têm grupos. O `ProfileDef` guarda `id`, `group`, `profile`, `extras` e `generics`, e os grupos `caches` (`CacheSizes`, com `icache_kbit` e `dcache_kbit`) e `role` (`Role`, com `holdout` e `outside`). O `ProfileList` guarda `family`, `unit`, `seed` e `profiles`, e os grupos `project` (`ProjectFiles`, com `platform`, `synth`, `qsf`, `board` e `targets`) e `model` (`ModelTerms`, com `bits_per_block`, `reference_kbit`, `fixed` e `known_fit`). As `Settings` guardam os quatro caminhos e os grupos `tools` (`Tools`, com `riscv_tools` e `quartus_sh`) e `run` (`RunOptions`, com `keep`, `log` e `stop_after`).

## 6. Comando

```bash
riscv-tools --root <Insper-RISC-V> calibrate run --profiles Platform/boards/calibration/profiles/cyclone-v.yaml --raw Platform/boards/calibration/raw/cyclone-v [--only id1,id2] [--stop-after map|fit] [--riscv-tools "<comando>"] [--work-dir PASTA] [--lock ARQUIVO] [--keep] [--quartus-sh PROG]
riscv-tools --root <Insper-RISC-V> calibrate fit --profiles Platform/boards/calibration/profiles/cyclone-v.yaml --raw Platform/boards/calibration/raw/cyclone-v --table Platform/boards/calibration/cyclone-v.yaml
riscv-tools --root <Insper-RISC-V> calibrate verify --profiles Platform/boards/calibration/profiles/verify-de0-nano.yaml --raw Platform/boards/calibration/raw/verify-de0-nano --table Platform/boards/calibration/cyclone-iv-e.yaml --output Platform/boards/calibration/verification/de0-nano.yaml [--anchor p1_rv32i]
```

O `calibrate fit` exige `--table`, e o `verify` exige `--table` e `--output`. O `--quartus-sh` (padrão `quartus_sh`) troca o executável da medida. Uma medida, um ajuste ou uma verificação que falha termina com status 1.

Sem `--work-dir`, as cópias ficam numa pasta temporária nova, privada do usuário, removida ao fim (salvo `--keep`); o caminho é impresso.

## 7. Testes

`tests/test_calibration.py` usa um `riscv-tools` e um `quartus_sh` de mentira e cobre os nomes de perfil, a escrita do perfil no `platform.yaml`, a complementação do pacote, o hash das fontes, o registro, a retomada, o erro de síntese, o travamento e o ajuste que recupera coeficientes conhecidos.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
