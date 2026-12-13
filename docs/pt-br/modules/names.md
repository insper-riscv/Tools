# `names`

Os dois nomes de cada chave que liga um recurso. Os prefixos `HAS_` e `IS_` dão lugar a prefixos que dizem o que o nome liga, um repositório de cada vez, e nesse intervalo o Tools lê os dois.

## 1. Tabela

| Nome atual | Nome novo |
| :--- | :--- |
| `IS_64`, `IS_E` | `RV64`, `RVE` |
| `HAS_M` e as demais extensões | `ISA_M` e `ISA_<EXTENSÃO>` |
| `HAS_INTERRUPTS`, `HAS_ACCESS_FAULTS` | `PRIV_M_INTERRUPTS`, `PRIV_ACCESS_FAULTS` |
| `HAS_ICACHE`, `HAS_DCACHE` | `MEM_L1I`, `MEM_L1D` |
| `HAS_ANY_COUNTER` | `CAP_COUNTERS` |
| `has_dcache_bypass`, `has_trace`, `has_e` | `mem_l1d_bypass`, `dbg_trace`, `rve` |
| `has_uart`, `has_uart_jtag`, `has_uart_pins`, `has_timer`, `has_switches`, `has_keys`, `has_display`, `has_peripherals` | O mesmo com `soc_` no lugar de `has_` |
| `has_flash_ctrl`, `has_flash_controller` | `soc_flash_ctrl` |
| `has_dp`, `has_rw`, `has_tone`, `has_flow_control` | `opt_dp`, `opt_rw`, `opt_tone`, `opt_flow_control` |

As constantes ficam em maiúsculas e os generics em minúsculas, com o mesmo prefixo. `HAS_MULTIPLICATION` e `HAS_SSCOF` não têm nome novo, porque são derivados que o RTL deixa de usar.

## 2. Entradas

Os dois nomes valem em tudo o que se escreve para o Tools. Dois nomes da mesma chave com valores diferentes são um erro, que cita os dois.

| Entrada | Exemplo com o nome novo |
| :--- | :--- |
| `--set` do `generate-config-pkg` | `--set RV64=true --set ISA_M=true` |
| Matriz de perfis (`generics`, `generic` e `implies`) | `{name: M, generic: isa_m, base_letter: m}` |
| Campos de um periférico no `platform.yaml` | `opt_flow_control: true` |

O `platform show` e o `platform apply` devolvem os campos com o nome que o `describe` oferece, o atual, e o `apply` grava com o nome que o arquivo já escreve.

## 3. Arquivos gerados

O que o Tools escreve precisa compilar com o RTL que está ao lado, antes e depois de ele adotar os nomes novos.

| Saída | Qual nome sai |
| :--- | :--- |
| `config_pkg`, pacote do mapa e `boot_config.h` | O nome atual sempre, e o novo como apelido quando o `config_pkg` padrão do Common-Components do projeto já declara `ISA_M` |
| Generics do SoC, dos periféricos externos e do topo ASIC | O nome que a entidade do projeto declara; o atual quando ela não é encontrada |
| `sim.parameters` e `act.sim_parameters` | O nome que o toplevel declara, qualquer que seja o escrito |

Um apelido é uma constante com o valor da atual, como `constant ISA_M : boolean := HAS_M;`, ou uma macro que aponta para a atual, como `#define RV_ISA_M RV32_HAS_M`. As macros novas não dizem 32, para servirem também ao RV64: `RV_ISA_<EXTENSÃO>`, `RV_PRIV_M_INTERRUPTS`, `RV_PRIV_ACCESS_FAULTS` e `RV_RVE`. Um projeto cujo Common-Components ainda não tem os nomes novos não ganha nenhum deles. Os valores podem mudar mesmo assim, porque o `config_pkg` e o pacote do mapa ligam as extensões que a escolhida carrega, como `HAS_ZMMUL` com `HAS_M` ([memory_map](memory_map.md)).

O `config_pkg` padrão é procurado a partir do arquivo de plataforma, subindo pelas pastas, em `Common-Components/src`, `src/common/src` e `src`. Um generic não aceita apelido, então o Tools lê a entidade nos manifestos `provides` do projeto e dos submódulos dele.

## 4. Testes

| Teste | O que cobre |
| :--- | :--- |
| `tests/test_names.py` | A leitura dos dois nomes em `--set`, na matriz e nos periféricos, e a recusa de valores diferentes |
| `tests/test_rtl_names.py` | Os apelidos, as macros novas, o nome de cada generic conforme a entidade e os parâmetros de simulação |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
