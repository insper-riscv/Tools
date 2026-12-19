# `certify`

Compila e roda a suíte ACT4 (RISC-V Architectural Certification Tests), a `riscv-arch-test` oficial, em vez dos testes escolhidos de um projeto. Os ELFs do ACT4 se conferem sozinhos, sem golden JSON, e sinalizam a conclusão pelo HTIF `tohost`. O `certify` os roda sob cocotb/GHDL e o `certify-board` na placa.

## 1. Etapas do `certify`

1. O `make` do próprio ACT4 (em `act.vendor_dir`) compila os ELFs do alvo do projeto. O projeto só fornece a configuração do DUT (YAML do alvo, YAML do UDB, header de macros, linker script).
2. Cada ELF é separado por endereço nas imagens da tabela abaixo (`.hex`, uma palavra por linha) e roda no toplevel de `sim.toplevel`, com `sim.vhdl_sources` (ou `sim.targets`) e `sim.ghdl_std`.

| Chaves definidas | Plataforma | Imagens (nomes usados nos generics) | Módulo de teste do projeto |
| :--- | :--- | :--- | :--- |
| `act.data_base` e `act.boot_memory_bytes` | Código abaixo da memória de dados | `{boot_hex_path}`, `{hex_path}`, `{data_hex_path}` | `tools.riscv_build.act.sim.test_act` |
| `act.sdram_base` | Tudo na SDRAM | `{boot_hex_path}`, `{sdram_hex_path}`, `{hex_path}` (igual à de boot) | `tools.riscv_build.act.sim.test_act_sdram` |
| `act.flash_base` e `act.sdram_base` | Código na memória de instruções, dados na SDRAM | `{boot_hex_path}`, `{hex_path}`, `{sdram_hex_path}` | `tools.riscv_build.act.sim.test_act_sdram` |

Os nomes dos módulos de teste são fixos, e o projeto os fornece. Os generics vêm de `sim.parameters` com `act.sim_parameters` por cima, e só aceitam os nomes de imagem da linha em uso.

O `certify` aplica ao toplevel o mesmo `sim:` que o [`sim`](sim_runner.md): variáveis de ambiente nos caminhos das fontes, `sim.ghdl_flags`, `sim.libraries`, `sim.run_files`, `sim.env` e a retirada dos generics desligados que o topo não declara. Em `sim.run_files` e `sim.env`, `{boot_memory_hex_path}` é a imagem de boot e os nomes das imagens `.mif` ficam vazios, porque o ACT4 só grava `.hex`; uma entrada de `sim.run_files` que pede uma imagem vazia é um erro.

## 2. Na placa (`certify-board`)

A placa já precisa estar programada com a plataforma da SDRAM e com o núcleo parado. Para cada ELF o hospedeiro zera a região da SDRAM, carrega o ELF pela porta de depuração, reinicia o núcleo pelo `fromhost` e espera o `tohost`. Com `act.flash_base` o código vai para o armazenamento da memória de instruções e os dados para a SDRAM. Sem ele, a memória de instruções recebe uma vez um salto para `act.sdram_base`, gravado depois de o primeiro ELF estar na SDRAM; um gravador que libera o núcleo sozinho dispensa o `fromhost` desse primeiro ELF.

| Opção | Efeito |
| :--- | :--- |
| `--only A,B` | Roda só os ELFs nomeados |
| `--extensions LISTA` | Substitui `act.extensions` (vale também no `certify`) |
| `--build-only` | Compila os ELFs e para, sem placa |
| `--skip-build` | Usa os ELFs de uma compilação anterior |

## 3. Configuração

| Chave | Significado |
| :--- | :--- |
| `act.vendor_dir` | Framework ACT4 versionado (padrão `vendor/riscv-arch-test`). |
| `act.target_config` | O `test_config.yaml` do alvo ACT4 do projeto. Obrigatória. |
| `act.extensions` | Extensões repassadas ao `make ... EXTENSIONS=` (padrão `"I,M"`). |
| `act.jobs` | Paralelismo do `make` (padrão `0`, detecção do ACT4). |
| `act.sim_parameters` | Mesclado sobre `sim.parameters`, por exemplo para memórias maiores (`instr_addr_width`). Vazio por padrão. |
| `act.data_base`, `act.boot_memory_bytes` | Primeiro endereço da memória de dados e tamanho da memória de boot. Obrigatórias sem `act.sdram_base`. |
| `act.sdram_base` | Primeiro endereço da SDRAM, alinhado a 4 KiB. Obrigatória no `certify-board` e com `act.flash_base`. |
| `act.flash_base` | Primeiro endereço da memória de instruções, quando o código fica nela. |
| `act.sdram_region_bytes` | Placa: bytes da SDRAM zerados antes de cada ELF (padrão `0x100000`); um ELF que termina depois deles, ou com o `tohost` fora deles, é reportado como FAIL sem rodar. |
| `act.board_timeout_s` | Placa: segundos de espera por ELF (padrão `30`). |
| `act.board_display` | Placa: mostra `AC` e o número do ELF no display e mantém o primeiro LED vermelho aceso após uma falha (padrão `false`). |
| `act.flash_words` | Placa: palavras do armazenamento da memória de instruções, obrigatória com `act.flash_base`; um ELF com código maior é reportado como FAIL sem rodar, e a suíte segue. |
| `act.flash_bank`, `act.flash_entry` | Placa: para a memória de boot que só executa uma banca válida (`instr_banks.banks`), o nome da banca e o endereço em que o código é ligado. |
| `act.data_tests` | ELFs que reescrevem o próprio código e vêm de uma variante do alvo, com o corpo do teste na memória de dados (padrão vazio). |
| `act.data_target_config` | O `test_config.yaml` da variante. Obrigatória com `act.data_tests`. |
| `act.data_extensions` | Extensões da variante; vazio vale `act.extensions`. |

O `certify-board` também usa `memory.data_base`, `memory.fromhost_addr` e as chaves de `quartus` da gravação e da memória de dados.

## 4. Pré-requisitos

- A toolchain GCC RISC-V no `PATH`, que a imagem `ci-elf` do [insper-riscv/Infra](https://github.com/insper-riscv/Infra) já traz, ou instalada como no `manual/GCC_SETUP.md` dele.
- O GHDL no `PATH` (o cocotb já é dependência do pacote).
- A toolchain Ruby, Bundler e UDB do ACT4 e o checkout apontado por `act.vendor_dir`.
- No `certify-board`, o Quartus e a placa.

## 5. Testes

| Teste | O que verifica |
| :--- | :--- |
| `tests/test_certify_images.py` | As imagens e o salto da memória de boot |
| `tests/test_certify_suite_elfs.py` | A escolha entre os ELFs do alvo e os da variante |
| `tests/test_certify_sim_settings.py` | O `sim:` que o `certify` repassa à simulação |
| `tests/test_certify_board.py` | O salto na memória de instruções, a imagem da banca, o display e o método de gravação |
| `tests/test_certify_board_order.py` | A ordem entre a carga da SDRAM, o salto e o `fromhost` |
| `tests/test_certify_board_region.py` | A imagem da SDRAM e a recusa de um ELF que não cabe na região |
| `tests/test_certify_board_root.py` | O `--root` chega ao gravador da memória de instruções |
| `tests/test_certify_elf_checks.py` | A recusa de um arquivo que não é ELF32 little-endian e de um símbolo indefinido |

Nenhum teste roda o ACT4 em si.

## 6. Uso

```bash
uv run riscv-tools --config /path/to/project/config.yaml certify
uv run riscv-tools --config /path/to/project/config.yaml certify-board --build-only
uv run riscv-tools --config /path/to/project/config.yaml certify-board --skip-build
```

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
