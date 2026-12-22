# `vhdl_style`

Faz o [VSG](https://vhdl-style-guide.readthedocs.io) conferir o estilo dos arquivos VHDL de um repositório, com a configuração e as regras locais do projeto. O guia de estilo é o [guia de VHDL da organização](https://github.com/insper-riscv/.github/blob/main/contributing/pt-br/vhdl.md), e cada repositório só descobria que um arquivo o desrespeita quando alguém revisava à mão. O VSG é a única ferramenta de estilo: ele traz as regras de formato, de nome e de comprimento, e as regras locais acrescentam o que o VSG não conhece.

## 1. O que o módulo guarda

| Dado | Conteúdo |
| :--- | :--- |
| `vsg.yaml` | Configuração do VSG para todo o projeto, cada desvio do padrão justificado em comentário |
| `vsg-board.yaml` | Camada para os topos de placa, que desliga as regras de nome |
| `local_rules/` | As regras locais, um arquivo por regra, mais o módulo de apoio que elas compartilham |
| `vendor_primitives.yaml` | Lista das primitivas de fabricante que a `component_900` aceita por `component`, cada uma com justificativa e, quando exigida, a biblioteca visível |

## 2. Regras locais

Cada regra tem o identificador `<grupo>_900` e a mensagem em português, com a seção do `CONTRIBUTING.md` que ela cobra. Nenhuma corrige o arquivo.

| Regra | O que confere |
| :--- | :--- |
| `header_900` | O arquivo abre com o cabeçalho: uma linha de `=` (de qualquer largura), a descrição e uma linha de fechamento |
| `library_900` | Do pacote IEEE, só `std_logic_1164` e `numeric_std` |
| `component_900` | Nenhuma declaração nem instância com `component`, salvo as primitivas de fabricante de `vendor_primitives.yaml`; a instância é direta, `inst_x : entity work.x` |
| `port_map_900` | Toda associação de um `port map` é por nome (`i_porta => sinal`) |
| `docstring_900` | Todo `generic`, `port`, `constant`, `subtype`, `type`, `signal`, `alias` e `variable` tem um comentário na linha imediatamente acima; um comentário no fim da linha ou uma linha só de separador não vale |

A `component_900` não tem exceção para código nosso nem para IP gerado que não esteja na lista (PLL `pll_0002`), cujo arquivo o repositório deixa de fora em `tree.vhdl_style.exclude` do `paths.yaml`. A única exceção são os nomes de `vendor_primitives.yaml`: as macros do alvo ASIC (`rom_1r`, `sram_1rw`, `sram_2rw` e `io_pad_bidir`), que não têm arquitetura para a síntese mantê-las como caixas-pretas e valem em qualquer arquivo, `altsyncram` e `sld_virtual_jtag`, que o Quartus Lite expõe só como `component` do pacote `altera_mf_components`, e `sdram_platform_pll`, IP gerado pelo Quartus em Verilog, sem entidade VHDL visível na biblioteca `work`. Nenhum tem unidade primária de entidade, e o `quartus_map` 25.1 rejeita `entity` para eles com o erro 10481. A entrada que declara `requires_library` (as duas do `altera_mf`) só vale no arquivo em que a biblioteca está visível, por `library altera_mf;` ou por `use altera_mf.altera_mf_components.all;`; `sdram_platform_pll` vale em qualquer arquivo. A exceção cobre a declaração, `inst_x : component nome` e `inst_x : nome`; qualquer outro nome continua acusado. Para incluir um nome, acrescente nome, justificativa e, se couber, `requires_library` ao `vendor_primitives.yaml`. A `instantiation_034` do VSG, que não conhece a lista, fica desativada no `vsg.yaml`. Os parâmetros de uma função ou de um procedimento não são declarações para a `docstring_900`. Um `--fix` do VSG que separa `signal a, b : t;` em duas linhas deixa a segunda sem comentário, e a `docstring_900` a acusa.

Os prefixos de porta, as constantes em `UPPER_SNAKE_CASE`, os tipos com `_t`, os subtipos com `_st`, os rótulos de instância com `inst_`, os de generate com `gen_` e os de processo com `proc_` são regras do próprio VSG (`port_600` a `port_602`, `constant_004`, `type_600`, `subtype_600`, `instantiation_601`, `process_036` e `generate_017`), configuradas no `vsg.yaml`; todas aplicam o prefixo configurado. A `process_600` do VSG só aceita sufixo (`_proc`) e fica desativada; o prefixo `proc_` é conferido pela `process_036`.

## 3. Arquivos conferidos

`riscv-tools vhdl-files` lista `src/**/*.vhd` e `tests/vhdl/*.vhd`, sem o código de terceiros, os submódulos e o que o `paths.yaml` exclui.

| Arquivo | Como é reconhecido |
| :--- | :--- |
| Código de terceiros | Pasta `vendor/` |
| Submódulo | Caminho no `.gitmodules` ou pasta com `.git`, como o `src/common` |
| Outros | Os globs de `tree.vhdl_style.exclude` no `paths.yaml`, relativos à raiz |

```yaml
tree:
  vhdl_style:
    exclude: ["src/gerado/*.vhd"]
```

Os topos de placa ficam na pasta de uma família de dispositivo (`cyclone-v/`, `cyclone-v-soc/`, `cyclone-iv-e/`, `cyclone-10-lp/` ou `max-10/`, sem distinção de maiúsculas), a mesma em que o `new-project` escreve a plataforma. Eles ficam na lista, mas à parte: `vhdl-files --board` os lista, e o VSG os confere com o `vsg-board.yaml` por cima do `vsg.yaml`. Os nomes de pino e de sinal vêm do `.qsf` do Quartus e não seguem as regras de nome, mas cabeçalho, bibliotecas, `component`, `port map` e docstrings valem como nos outros arquivos.

## 4. Subcomandos

Nenhum precisa de `--config`.

| Subcomando | O que faz |
| :--- | :--- |
| `vsg-config` | Imprime o caminho do `vsg.yaml`; com `--board`, o do `vsg-board.yaml` |
| `vsg-rules` | Imprime o caminho da pasta das regras locais |
| `vhdl-files` | Lista os arquivos conferidos, um por linha; com `--board`, os topos de placa |
| `check-vhdl-style` | Atalho que roda o VSG com a configuração e as regras do projeto sobre esses arquivos |

O `check-vhdl-style` aplica as regras que o CI exige, as cinco locais mais os prefixos de porta, as constantes, os tipos, os subtipos e os rótulos de instância e de processo. Com `--full` aplica todas as regras do `vsg.yaml`, inclusive indentação, alinhamento, caixa e comprimento. Sai com status 1 quando o VSG acusa algum desvio.

## 5. Uso

```bash
uv run riscv-tools --root <repositório> check-vhdl-style
uv run riscv-tools --root <repositório> check-vhdl-style --full
uv run riscv-tools --root <repositório> check-tree --kind memory --only vhdl-style
```

O VSG também roda direto, e `--fix` corrige formato:

```bash
cd <repositório>
vsg -c "$(riscv-tools vsg-config)" -lr "$(riscv-tools vsg-rules)" -ap -f $(riscv-tools vhdl-files)
vsg -c "$(riscv-tools vsg-config)" "$(riscv-tools vsg-config --board)" -lr "$(riscv-tools vsg-rules)" -ap -f $(riscv-tools vhdl-files --board)
```

Quem quiser um desvio local cria um `vsg.local.yaml` na raiz e o passa depois do `vsg.yaml`, em `-c`. A regra `vhdl-style` do `check-tree` roda a mesma conferência e só entra quando o `--only` a nomeia.

## 6. Passo de CI

Cada repositório de VHDL chama o subcomando num passo do job `VHDL: Syntax`, depois de montar o ambiente.

```yaml
      - name: VHDL style
        run: riscv-tools --root . check-vhdl-style
```

## 7. Escrever uma regra local

1. Um arquivo `<grupo>_900` em `local_rules/`, com uma regra de mesmo nome que herda da regra local do VSG e implementa a busca, devolvendo pares `(linha, mensagem)`.
2. A mensagem em português cita a seção do `CONTRIBUTING.md` violada.
3. O arquivo importa só o módulo de apoio, nunca o `riscv_tools`, porque o VSG pode rodar num ambiente à parte.
4. A regra entra na lista das regras exigidas quando o CI passa a exigi-la, e ganha fixtures que passam e que reprovam nos testes do estilo de VHDL.

## 8. Testes

| Comportamento verificado |
| :--- |
| Um arquivo que segue o guia passa em todas as regras. |
| Sem cabeçalho, o desvio sai na linha 1. |
| Cabeçalho sem descrição ou sem fechamento falha. |
| Cabeçalhos de 40 e de 100 colunas passam. |
| Outro pacote do IEEE falha. |
| `component` falha, e o comentário que o cita não. |
| O invólucro de PLL também falha. |
| `altsyncram` e `sld_virtual_jtag` por `component` passam com `library altera_mf`. |
| `inst_x : altsyncram` passa com `use altera_mf...` visível. |
| A declaração de uma primitiva da lista passa. |
| `sdram_platform_pll` passa em arquivo sem `altera_mf`. |
| Sem `altera_mf` visível a primitiva é acusada. |
| `meu_bloco` e `pll_0002` falham mesmo com a biblioteca. |
| `proc_x` e `proc_x_proc` passam. |
| `x` e `p_x` falham, no rótulo e no `end process`. |
| O processo sem rótulo é acusado pela `process_016`. |
| Portas, instâncias e generates aplicam o prefixo configurado. |
| A seta alinhada depois de `others` não é acusada (`element_association_100` desativada). |
| A instância `inst_x : component x` falha. |
| Associação posicional num `port map` falha. |
| Falta de comentário, comentário no fim da linha e separador falham. |
| Generics e portas exigem comentário. |
| Parâmetros de função não são declarações. |
| Os sinais reais do Memory, com um comentário para cinco nomes, passam. |
| Os quatro nomes que o `--fix` separou perdem o comentário e falham. |
| Os sinais reais do Insper-RISC-V depois do `--fix` falham. |
| Prefixo, constante, tipo e rótulo seguem as regras do VSG. |
| `vendor/` não entra na lista. |
| Arquivo com `altera_mf` entra na lista. |
| A instância `inst_x : nome` sem `entity` falha. |
| Os globs do `paths.yaml` ficam de fora. |
| Só `src/**` e `tests/vhdl/*.vhd` entram. |
| Os arquivos de um submódulo não entram. |
| Os topos de `cyclone-v/` só saem com `--board`. |
| Toda pasta de família separa os topos; `test/board/` não separa. |
| Topo de placa mantém os nomes de pino e ainda exige cabeçalho. |
| Linha longa passa no padrão e falha no `--full`. |
| Configuração, camada, lista de primitivas e as cinco regras são arquivos do pacote. |
| A mensagem cita o `CONTRIBUTING`. |
| O comando imprime OK, ou sai com 1 listando. |
| Os subcomandos imprimem caminhos e arquivos. |
| Os subcomandos rodam sem `--config`. |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
