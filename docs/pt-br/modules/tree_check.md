# `tree_check`

Confere que a árvore de um repositório segue o layout que todos compartilham. Os repositórios do projeto trocam submódulos, documentos e arquivos de configuração, e cada um só falha quando alguém tropeça no que ficou fora do lugar: um `README` sem a metade em inglês, um arquivo VHDL numa pasta que o build não lê, uma pasta com espaço no nome que o Quartus parte em dois. Este módulo lê a árvore e falha na primeira mudança que a desvia do layout, então uma movimentação de arquivos é conferida antes de qualquer build.

## 1. Regras

Cada regra olha um aspecto da árvore e vale para alguns tipos de repositório. O tipo decide quais regras rodam.

| Regra | O que confere | Tipos |
| :--- | :--- | :--- |
| `standard-files` | Os arquivos que todo repositório do tipo tem: licença, `README`, `CONTRIBUTING`, `AUTHORS`, `CITATION.cff`, `.gitignore` e `.github/workflows`; nos de VHDL também `Makefile`, `paths.yaml`, `pyproject.toml`, `uv.lock`, `src/` e, em `tests/python/`, `runner.py`, `tests.json` e `unittests/`; nos que têm provas, `formal/run.py` (o `formal/run.sh` antigo ainda vale, para os repositórios migrarem um de cada vez) | todos |
| `language-pairs` | `README`, `CONTRIBUTING` e `AUTHORS` existem nas duas línguas, e todo `.md` de `docs/pt-br/` tem o espelho em `docs/en/` com o mesmo caminho, salvo os pares `.en.md`, que uma pasta de idioma não exige | todos |
| `vhdl-location` | Nenhum `.vhd` fora de `src/`, `base/src/` e `tests/vhdl/` | VHDL |
| `common-submodule` | O Common-Components está montado em `src/common` | `core`, `memory`, `peripherals` |
| `folder-names` | Nomes de pasta em minúsculas, dígitos, hífen, ponto e sublinhado, sem espaço nem acento | VHDL |
| `entity-coverage` | Toda entidade de RTL de `src/` e de `base/src/` tem uma entrada em `tests/python/tests.json` com ela (ou o testbench `<nome>_tb`) como `toplevel` e o arquivo dela em `sources`; toda entidade da tabela `formal` tem a prova em `formal/` | VHDL |
| `manifest` | A seção `provides` do `paths.yaml` lista cada `.vhd` de `src/` e de `base/src/` uma única vez, só arquivos que existem e dependências sem ciclo; sem a seção, a regra não confere nada. Confere também a forma das seções `ipxact` e `interfaces` (ver [ipxact](ipxact.md)) | VHDL |
| `provides-required` | O `paths.yaml` declara a seção `provides`; um repositório de VHDL que a perde (por um merge ou uma reescrita do arquivo) falha em vez de desligar em silêncio a regra `manifest` e o `riscv-tools sources`. A chave `tree.require_provides` troca o padrão do tipo | todos (exige nos de VHDL) |

A regra `vhdl-style` é opcional e só roda quando o `--only` a nomeia, porque o CI tem um passo próprio para o estilo.

| Regra | O que confere | Tipos |
| :--- | :--- | :--- |
| `vhdl-style` | Os arquivos VHDL seguem o guia de estilo, como o `check-vhdl-style` confere (ver [vhdl_style](vhdl_style.md)) | VHDL |

A regra `purity` também é opcional e só roda quando o `--only` a nomeia, porque cada repositório a liga quando os nomes de fornecedor dele já estão nas pastas de fornecedor.

| Regra | O que confere | Tipos |
| :--- | :--- | :--- |
| `purity` | Nenhum nome de placa, de família FPGA, de dispositivo ou de primitiva de fornecedor em arquivo fora das pastas de fornecedor (ver [Pureza](#3-pureza)) | VHDL |

A regra de cobertura deixa de fora os modelos de simulação (pastas `sim` e `tests`), o código de `vendor/`, os IPs do Quartus (inclusive todo arquivo cujo texto cita `altera_mf`) e os arquivos das pastas de família de FPGA, como `cyclone-v/` e `max-10/`. A prova de uma entidade é `formal/<nome>.sv`, `formal/<nome>_props.sv` ou `formal/<nome>/props.sv`, ou os arquivos que a tabela `formal` nomeia para ela. Uma exceção dispensa só o teste de entidade, nunca a prova.

Os tipos são `common-components`, `core`, `memory`, `peripherals`, `top`, `tests`, `certification`, `infra` e `tools`. Os cinco primeiros são os de VHDL. Só o `common-components` não tem `formal/`.

A varredura deixa de fora as pastas ocultas, a saída de build (`build`, `sim_build`, `output_files`, `db`, `incremental_db`), o código de terceiros em `vendor/` e qualquer pasta que seja um repositório próprio, como um submódulo, cujo layout se confere no repositório dele. Um submódulo é reconhecido pelo caminho declarado no `.gitmodules` da raiz, de modo que uma cópia sem `.git` (um `rsync`, por exemplo) também o deixa de fora, e por uma entrada `.git` dentro da pasta. Todas as regras que listam arquivos usam essa mesma varredura: os `.vhd` de `src/common` pertencem ao manifesto do Common-Components e não entram nas regras `manifest`, `entity-coverage`, `vhdl-location`, `folder-names` e `vhdl-style` do repositório que o monta.

## 2. Configuração

Sem seção no `config.yaml`. O `paths.yaml` do repositório pode ter uma seção `tree` com as pastas que são identificadores da ISA ou de um periférico e por isso mantêm as maiúsculas.

```yaml
tree:
  identifier_folders: [I, M, Zicsr, Zicntr, Zihpm, Zifencei, Zicclsm, ISA]
```

A regra de cobertura lê a subseção `coverage`. A tabela `formal` é uma lista de entidades ou um mapa da entidade para os arquivos da prova. As exceções (por exemplo, um invólucro que só instancia um IP) levam sempre a justificativa, e uma exceção sem texto ou para uma entidade que não existe é um problema.

```yaml
tree:
  coverage:
    formal:
      sdram_arbiter: []
      axi_master_bridge: [formal/axi_master/props.sv]
    exceptions:
      boot_memory_shell: instancia só o IP, coberto pela síntese e pela placa
```

A regra `manifest` lê a seção `provides` da raiz do `paths.yaml`. Cada componente lista em `sources` os arquivos na ordem de análise do GHDL e em `requires` os componentes de que precisa: um nome sem prefixo é do mesmo repositório e `<repositório>/<componente>` é de outro. O nome do repositório vem da chave `repository` da raiz, ou da pasta quando ela falta. Um componente sem `sources` e com `requires` só agrupa outros (o topo de uma placa gerada usa isso para dar a lista de fontes do projeto). O componente pode ter ainda `needs`, a lista dos tipos de recurso de placa de que depende; um tipo fora do conjunto conhecido é um problema do manifesto.

```yaml
repository: Core
provides:
  Zicntr:
    requires: [constants]
    sources: [src/Zicntr/counter64.vhd, src/Zicntr/tick_divider.vhd]
```

A regra `provides-required` exige a seção nos cinco tipos de VHDL. Um repositório que não deve tê-la escreve `require_provides: false` na seção `tree`, e um tipo que não é de VHDL pede a seção com `require_provides: true`. Qualquer outro valor é um problema.

```yaml
tree:
  require_provides: true
```

## 3. Pureza

A parte portável de um repositório (o SoC, o núcleo, as memórias) conversa com os vizinhos por contratos de interface e não cita placa, família nem primitiva de fornecedor. Esses nomes ficam nas pastas de fornecedor (`altera/`) e nos dados de placa (`boards/`). A regra `purity` lê, na mesma varredura das outras regras, os arquivos de fora dessas pastas e reporta cada termo achado, com a primeira linha e a contagem:

```text
TREE purity src/memória de instruções/Cyclone-V/flash.vhd:2: primitives:altsyncram* (4x) outside the vendor folders
```

Os termos são dado. O arquivo `src/riscv_tools/tree_check/purity.yaml` traz os padrões, em cinco grupos: `primitives` (`altsyncram`, `altpll`, `altera_*`, `sld_virtual_jtag`, `intended_device_family`), `families`, `boards`, `devices` e `idcodes`. A comparação ignora maiúsculas, tem limite de palavra à esquerda, aceita hífen, sublinhado, espaço ou nada onde o termo tem `-` ou espaço, e não aceita letra logo depois do termo, a não ser que ele termine em `*`. A mesma lista diz as pastas de fornecedor (`altera`, `boards`, em qualquer profundidade, sem diferença de maiúsculas) e as extensões lidas (`.vhd`, `.vhdl`, `.v`, `.sv`, `.vh`).

O `paths.yaml` do repositório acrescenta a esses dados na subseção `purity` da seção `tree`: `terms` (grupo e termos), `vendor_folders`, `suffixes` e `exceptions`. Uma exceção é um caminho, uma pasta ou um padrão (`fnmatch`) com a justificativa. Uma exceção sem justificativa e uma que não dispensa arquivo nenhum são problemas.

```yaml
tree:
  purity:
    terms:
      boards: [nova-placa]
    vendor_folders: [intel]
    exceptions:
      src/legado/top.vhd: invólucro mantido até o pacote de placa existir
```

## 4. Seleção das regras

A opção `--only` restringe a verificação às regras listadas. Uma regra que não vale para o tipo é um erro, não um passo vazio.

## 5. Testes

| Comportamento verificado |
| :--- |
| Uma árvore que cumpre todas as regras passa. |
| Cada arquivo padrão ausente é reportado pelo nome. |
| O tipo sem provas não precisa de `formal/run.py`. |
| Um repositório que ainda tem `formal/run.sh` passa. |
| Sem `run.py` nem `run.sh`, o problema reportado cita `formal/run.py`. |
| Um `README` sem a metade em inglês é reportado. |
| Um documento sem o espelho na outra língua é reportado nos dois sentidos. |
| Um `.vhd` fora de `src/` e `tests/vhdl/` falha. |
| Saída de build e pastas de submódulo não são conferidas. |
| O Common-Components precisa estar declarado em `src/common`. |
| O submódulo de `src/common` precisa ser o Common-Components. |
| Sem `.gitmodules`, o submódulo não está montado. |
| A regra `manifest` não cobra os arquivos de um submódulo montado. |
| Uma cópia sem `.git` também deixa o submódulo do `.gitmodules` de fora. |
| `entity-coverage` e `vhdl-location` pulam os arquivos do submódulo. |
| Só os caminhos do `.gitmodules` ficam de fora. |
| Espaço, acento e maiúscula em nome de pasta são reportados. |
| Os identificadores listados no `paths.yaml` mantêm as maiúsculas. |
| O código de terceiros mantém os nomes de origem. |
| As regras de VHDL não valem para os outros tipos. |
| Um tipo ou uma regra que não existe ou não vale falha. |
| O comando imprime OK, ou sai com 1 listando os problemas, ou com 2 numa regra desconhecida. |
| O subcomando roda sem `--config`. |
| `entity-coverage` e `manifest` rodam por padrão nos tipos de VHDL, e `vhdl-style` só com o `--only`. |
| Um teste com a entidade como `toplevel` e o arquivo dela em `sources` a cobre. |
| O `toplevel` `<nome>_tb` conta como a entidade. |
| Um teste de sistema que só lista o arquivo não cobre a entidade. |
| O `toplevel` sem o arquivo em `sources` falha. |
| Modelos de simulação, IPs e `vendor/` não pedem teste. |
| A exceção exige justificativa e uma exceção velha falha. |
| Cada entidade da tabela `formal` exige o arquivo da prova. |
| `<nome>_props.sv`, `<nome>/props.sv` e um arquivo nomeado na tabela valem como prova. |
| Uma exceção dispensa o teste de entidade e mantém a exigência da prova. |
| A regra `manifest` reporta uma seção `interfaces` malformada. |
| Sem a seção `provides`, a regra `manifest` não confere nada. |
| Cada arquivo listado uma vez e existente passa. |
| Arquivo inexistente, listado duas vezes, sem componente, requisito desconhecido e ciclo são reportados. |
| Um componente sem `sources` e sem `requires` é reportado. |
| Um componente sem `sources` e com `requires` só agrupa e passa. |
| Um repositório de VHDL sem a seção `provides` falha. |
| Sem o `paths.yaml` também não há seção. |
| Declarar a seção cumpre a regra em todos os tipos. |
| Uma seção malformada é problema da regra `manifest`, não da ausência. |
| `require_provides: false` dispensa a seção num tipo de VHDL. |
| `require_provides: true` exige a seção num tipo que não é de VHDL. |
| Só `true` ou `false` vale. |
| O `check-tree` sem `--only` já pega a perda. |
| Nomear `vhdl-style` no `--only` reporta os desvios do guia. |
| Um arquivo que não cita placa, família nem primitiva passa. |
| Cada primitiva dos dados é reportada com arquivo e linha. |
| Maiúscula, hífen, sublinhado e a falta de separador são a mesma placa. |
| Família, dispositivo e IDCODE da JTAG também são nomes de placa. |
| `altera/` e `boards/` podem citar fornecedor, família e placa, em qualquer profundidade. |
| O limite de palavra deixa passar `alteração` e `altera o valor`. |
| Documentos e arquivos de placa não são fontes de RTL. |
| Vários acertos do mesmo termo num arquivo viram um problema só. |
| Caminho, pasta e padrão cobrem os arquivos que casam. |
| Exceção sem justificativa ou sem arquivo a dispensar é problema. |
| O `paths.yaml` acrescenta aos dados sem substituí-los. |
| Trocar o `purity.yaml` troca o veredito: nada está no código. |
| Pastas do `.gitmodules` ficam de fora. |
| A rodada padrão não a inclui e os tipos sem VHDL a recusam. |
| O comando sai com 1 e uma linha `TREE purity`, ou com 0 quando limpo. |

## 6. Uso

```bash
uv run riscv-tools --root <repositório> check-tree --kind core
uv run riscv-tools --root <repositório> check-tree --kind core --only standard-files,language-pairs
uv run riscv-tools --root <repositório> check-tree --kind core --only purity
```

Não precisa de `--config`. Status 1 e uma linha `TREE` por problema; feito para o CI de cada repositório, antes e depois de cada movimentação de arquivo.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
