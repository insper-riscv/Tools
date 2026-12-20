# `sim_runner`

Dirige a simulação cocotb/GHDL, a contraparte de simulação do [`orchestrator`](orchestrator.md), que dirige o hardware real por JTAG. Não tem conhecimento específico de DUT: o `test_module` cocotb do próprio projeto (veja Configuração abaixo) conhece a hierarquia real de sinais VHDL e consulta o `tohost` direto dos sinais simulados, a mesma convenção que o [`htif`](htif.md) usa no hardware real.

Precisa do GHDL no `PATH`; o cocotb já é dependência do pacote.

A CLI `sim` roda todas as entradas do manifest por padrão (`<build_dir>/sim/manifest.json`, ou o de `--manifest`). `--only` seleciona
testes pelo nome e `--exclude` omite testes pelo nome; as duas opções podem ser
repetidas e aceitam nomes separados por vírgulas. A exclusão prevalece quando
as duas opções citam o mesmo teste. Nomes desconhecidos e uma seleção final
vazia são erros.
Um valor de filtro explicitamente vazio também é erro, impedindo que uma
variável vazia de CI transforme `--only` numa execução da suíte inteira.

## 1. Configuração

| Chave | Significado |
| :--- | :--- |
| `sim.toplevel` | Entidade VHDL de topo que o GHDL elabora e à qual o cocotb se conecta. Sem padrão; específica do projeto. |
| `sim.vhdl_sources` | Fontes VHDL, em ordem de dependência (veja [`vhdl_sort`](vhdl_sort.md)). Sem padrão. |
| `sim.targets` | Componentes dos manifestos `provides` cujos arquivos, em ordem de dependência, são as fontes, no lugar de `sim.vhdl_sources` (por exemplo `[Project/x_map, Platform/modular_sim_top]`). Vazio por padrão. |
| `sim.variant` | Variante dos componentes de `sim.targets` ([sources.md](sources.md)); `asic` monta as memórias e os pinos sobre as macros. Vazio por padrão. |
| `sim.test_module` | O módulo de teste cocotb do próprio projeto. Sem padrão; é a peça que conhece os nomes de sinal do DUT e consulta o `tohost` dele. |
| `sim.ghdl_std` | Padrão VHDL contra o qual o GHDL analisa (padrão `"08"`, VHDL-2008). |
| `sim.parameters` | Generics VHDL definidos no toplevel na etapa de execução do GHDL, por exemplo um modelo de memória de instruções só de simulação que carrega a imagem por um generic em vez de uma variável de ambiente. Vazio por padrão. |
| `sim.config_pkg` | Texto do `config_pkg` do perfil, que o `platform sync` escreve a partir da plataforma. O runner o grava no diretório do perfil e o compila no lugar do `config_pkg.vhd` de `sim.vhdl_sources`, porque a base e as extensões do núcleo são constantes desse pacote e não generics do topo. Vazio por padrão, que mantém as fontes como estão. |
| `sim.hex_format` | `words` (padrão) ou `verilog`: o layout do `.hex` que o `compile --emit hex` escreve ([compiler](compiler.md), seção 6). |
| `sim.python_path` | Pastas, relativas à raiz do projeto, postas no caminho de módulos da simulação além da própria raiz. Vazio por padrão. |
| `sim.image` | `hex` (padrão) ou `mif`: a imagem que a simulação carrega, veja Simulando com as memórias do hardware abaixo. |
| `sim.ghdl_flags` | Argumentos extras do GHDL, aplicados nas etapas de análise, elaboração e execução. Vazio por padrão. |
| `sim.libraries` | Bibliotecas VHDL analisadas uma vez antes das fontes, como `{biblioteca: [arquivos]}`. Vazio por padrão. |
| `sim.run_files` | Arquivos copiados para o diretório de execução de cada teste, como `{nome do arquivo: origem}`. Vazio por padrão. |
| `sim.env` | Variáveis de ambiente extras para o módulo de teste cocotb, como `{nome: modelo}`. Vazio por padrão. |

`sim.parameters`, `sim.run_files` e `sim.env` usam modelos: `{hex_path}`, `{mif_path}`, `{boot_memory_hex_path}` e `{boot_memory_mif_path}` são substituídos por teste (veja [configuration.md](../configuration.md)).

Um generic de linha do PLIC (`*_irq_id`), ou um generic desligado (`false` ou `off`), que o toplevel não declara fica de fora.

## 2. Simulando com as memórias do hardware

Por padrão a simulação carrega imagens `.hex` em modelos de memória feitos de arrays VHDL simples. Um projeto cujo topo de hardware instancia a IP de memória do fornecedor (o `altsyncram` do Quartus) pode ser simulado com essa IP, para que as memórias simuladas se comportem como as da FPGA. As peças são todas configuração:

1. `sim.image: mif`, para cada teste carregar o `.mif` que o `compile --emit mif` escreve e que o hardware carrega, e para o `.mif` da memória de boot também ser gerado.
2. `sim.libraries`, com a biblioteca do fornecedor (no Quartus, `altera_mf_components.vhd` e depois `altera_mf.vhd`, do diretório `eda/sim_lib` da instalação, por uma variável de ambiente para o caminho não ficar fixo) e `sim.ghdl_flags` com o que essa biblioteca exige (`-fsynopsys -fexplicit -frelaxed`). A biblioteca é analisada uma vez por execução do `sim`, abaixo de `<build_dir>/sim/sim_work/<perfil-de-simulacao>/libraries`. Cada configuração `sim` distinta recebe um diretório de perfil estável e separado, com um prefixo legível do toplevel e uma impressão digital da configuração, evitando que unidades incompatíveis do GHDL atravessem perfis mesmo quando usam a mesma entidade de topo.
3. `sim.run_files`, porque a IP lê o conteúdo inicial de um nome de arquivo fixo no VHDL (por exemplo `init.mif`): cada entrada copia a imagem do teste, ou a da memória de boot, para esse nome no diretório de execução.
4. `sim.env`, para dizer a um módulo de teste escrito para outro topo (outros nomes de clock e reset, outro limite de tempo) o que dirigir.

O clock e o PLL não fazem parte disso: o modelo de simulação de um PLL em geral não é VHDL (o do Quartus é SystemVerilog, que o GHDL não roda), então o projeto fornece um substituto comportamental com as mesmas portas e parâmetros.

A chave `extends:` da configuração do projeto permite que isso seja um segundo arquivo curto ao lado do padrão, e o `--config` escolhe qual usar.

## 3. Memória da simulação

As memórias simuladas são vetores de sinais, que o GHDL aloca na pilha. Antes de simular, o runner sobe o limite de pilha do processo até o máximo permitido pelo sistema.

## 4. Pré-requisitos

- O GHDL no `PATH`.
- Com `sim.libraries`: as fontes da biblioteca de simulação do fornecedor.

## 5. Testes

Os testes são pulados quando o GHDL não está disponível.

| Teste | O que verifica |
| :--- | :--- |
| `tests/test_sim_runner.py::test_sim_runner_reports_pass` | Um DUT cujo teste passa é reportado como passou. |
| `tests/test_sim_runner.py::test_sim_runner_reports_fail` | Um DUT cujo teste falha é reportado como falhou. |
| `tests/test_sim_runner_results.py` | O `results.xml` de uma execução anterior é apagado antes de simular, então uma simulação que quebra não é reportada como passou. |
| `tests/test_sim_runner.py::test_sim_runner_parameters_reach_ghdl` | `sim.parameters` viram generics VHDL na etapa de execução do GHDL. |
| `tests/test_sim_runner.py::test_sim_runner_libraries_flags_run_files_and_env` | Uma biblioteca analisada à parte é encontrada, `sim.ghdl_flags` chegam a ela, `sim.run_files` caem no diretório de execução e `sim.env` chega ao módulo cocotb. |
| `tests/test_sim_runner.py::test_sim_runner_env_reaches_the_test_module` | Um valor esperado errado em `sim.env` faz o teste falhar, então o teste anterior prova que o valor chega. |
| `tests/test_sim_config_pkg.py::test_the_profile_copy_takes_the_place_of_the_file` | O `config_pkg` do perfil troca o `config_pkg.vhd` das fontes na mesma posição e o resto fica como está. |
| `tests/test_sim_config_pkg.py::test_an_empty_text_keeps_the_sources` | Sem `sim.config_pkg` as fontes não mudam. |
| `tests/test_sim_config_pkg.py::test_a_text_with_no_file_to_replace_is_refused` | Um `sim.config_pkg` sem `config_pkg.vhd` nas fontes é recusado. |
| `tests/test_config_from_platform.py::test_the_profile_reaches_the_core_through_the_config_pkg` | A base E e as extensões do perfil saem como constantes do `sim.config_pkg`, não como `sim.parameters`. |
| `tests/test_sim_runner_python_path.py::test_extend_python_path_adds_the_root_relative_entries_once` | As entradas de `sim.python_path` (e a raiz do projeto) entram uma vez no `sys.path`, antes do que já está lá. |
| `tests/test_sim_runner.py::test_build_libraries_needs_the_flags_the_library_needs` | Uma biblioteca que exige `-fsynopsys` não é analisada sem ele. |
| `tests/test_sim_runner.py::test_expand_env_replaces_variables` | `$VAR` e `${VAR}` num caminho são substituídos a partir do ambiente. |
| `tests/test_sim_runner.py::test_expand_env_rejects_an_unset_variable` | Uma variável não definida é um erro que a nomeia. |
| `tests/test_sim_runner.py::test_run_suite_isolates_work_directories_by_simulation_profile` | Configurações `sim` diferentes que compartilham um toplevel usam diretórios de trabalho distintos do GHDL, enquanto repetir o mesmo perfil reaproveita seu caminho estável. |
| `tests/test_sim_memories.py` | O limite de pilha sobe até o máximo. |
| `tests/test_config_extends.py` | O `extends:` mescla por cima da base, substitui listas, é relativo ao arquivo que o declara, rejeita um laço e deixa uma configuração sem ele inalterada. |

## 6. Uso

```bash
uv sync
uv run riscv-tools --config /path/to/project/config.yaml compile --emit hex
uv run riscv-tools --config /path/to/project/config.yaml sim
uv run riscv-tools --config /path/to/project/config.yaml sim --exclude uart-echo,uart-tx
```

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
