# `sources`

Emite a lista ordenada dos arquivos de um alvo, lida dos manifestos `provides` dos repositórios. As listas de fontes dos `config*.yaml`, do `tests.json` e do projeto do Quartus repetem os mesmos caminhos em vários lugares, e acrescentar um arquivo exigia editar todas. Com o manifesto, cada arquivo é declarado uma vez no repositório que o tem, e este módulo monta a lista de qualquer alvo a partir dele.

## 1. Resolução

O alvo é um componente, escrito como `<repositório>/<componente>`; um nome sem prefixo é um componente do repositório da raiz. A saída traz os componentes de `requires` antes do alvo, em profundidade e na ordem em que o manifesto os lista, e depois os `sources` do próprio componente na ordem declarada. Nenhum arquivo aparece duas vezes, e os caminhos saem relativos à raiz, também para os arquivos de repositórios montados abaixo dela.

Os manifestos lidos são o da própria raiz e os dos repositórios montados abaixo dela: os submódulos do `.gitmodules`, os dos submódulos abaixo deles (uma raiz cujo único submódulo é o `Platform` alcança os módulos como `Platform/Core`, `Platform/Memory` e assim por diante, e uma raiz que lista os módulos alcança-os como `Core` e `Memory`) e o `src/common`. Um repositório visto duas vezes fica com a primeira pasta encontrada. Os arquivos de um submódulo nunca vêm da listagem de pastas da raiz, só do manifesto do próprio submódulo, e um `requires: <repositório>/<componente>` segue para esse manifesto quando o outro repositório declara `provides`. O formato do manifesto está em [tree_check](tree_check.md).

## 2. Pacote de configuração gerado

O `config_pkg.vhd` do Common-Components é o pacote padrão de constantes, e a plataforma gera outro com o mesmo nome de unidade (ver [config_package](config_package.md)). A lista mantém um só arquivo com esse nome, o de um repositório que não é o Common-Components, na posição em que o padrão estaria, de modo que toda unidade que o usa vem depois dele. Sem um gerado na lista, o padrão fica.

## 3. Variantes

`--variant asic` troca componentes inteiros pelos do alvo ASIC antes de seguir os `requires` deles. Os componentes que dependem do trocado não mudam.

| Componente | Na variante `asic` |
| :--- | :--- |
| `Memory/block_ram` | `Memory/block_ram_asic` |
| `Peripherals/gpio_pads` | `Peripherals/gpio_pads_asic` |

## 4. Recursos de placa

O componente pode declarar em `needs` os tipos de recurso de placa de que depende (`block_ram`, `sdram`, `sram`, `nor`, `onchip_flash`, `serial_flash`, `vjtag`). A listagem de arquivos ignora a chave. O validador de placas percorre o mesmo fecho e une os `needs` dos componentes alcançados (ver [board_check](board_check.md)).

## 5. Erros

O comando sai com status 2 e uma linha `sources:` quando um manifesto está malformado, quando o repositório ou o componente de um alvo ou de um `requires` não é encontrado e quando os requisitos formam um ciclo.

## 6. Testes

| Teste | O que verifica |
| :--- | :--- |
| `tests/test_manifest_sources.py::test_sources_orders_dependencies_first` | Os requisitos de outro repositório vêm antes do alvo. |
| `tests/test_manifest_sources.py::test_sources_rejects_unknown_targets` | Componente, repositório ou manifesto ausente falha. |
| `tests/test_manifest_sources.py::test_the_repository_name_defaults_to_the_folder` | Sem `repository`, a pasta da raiz dá o nome. |
| `tests/test_manifest_sources.py::test_the_subcommand_prints_and_fails` | O comando imprime um caminho por linha e sai com 2 num erro. |
| `tests/test_sources_workspace.py::test_a_top_resolves_requires_across_the_submodules` | Um topo resolve `requires` de Core e Memory, que por sua vez pedem o Common-Components, sem repetir arquivo. |
| `tests/test_sources_workspace.py::test_a_root_with_only_the_platform_follows_its_nested_modules` | Uma raiz cujo único submódulo é o Platform monta `Platform/Core`, `Platform/Memory` e `Platform/Common-Components`. |
| `tests/test_sources_config_pkg.py` | O `config_pkg` gerado toma o lugar do padrão, em qualquer ordem de `requires`, e sem ele o padrão fica. |
| `tests/test_sources_workspace.py::test_a_leaf_reaches_the_common_components_at_src_common` | Um repositório que monta o Common-Components em `src/common` o encontra ali. |

## 7. Uso

```bash
uv run riscv-tools --root <repositório> sources core
uv run riscv-tools --root <repositório> sources Core/core Memory/cache
```

Não precisa de `--config`.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
