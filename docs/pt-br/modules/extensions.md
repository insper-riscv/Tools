# `extensions`

Guarda a única tabela de extensões do projeto e confere, em cada repositório, o que sai dela. Uma extensão nova entra com uma linha na tabela e uma pasta `src/<nome>/` no `Core`.

## 1. A tabela

A tabela é o arquivo `src/riscv_tools/extensions/table.yaml`. A ordem das linhas é a das declarações no `config_pkg`.

| Chave | Significado |
| :--- | :--- |
| `name` | Nome da extensão |
| `constant` | Constante do `config_pkg` |
| `switch` | Chave usada pelo Tools e nos pacotes gerados; sem ela, o nome da constante em minúsculas |
| `section` | Grupo da declaração: `memory`, `base`, `misa`, `bitmanip`, `compressed`, `control` ou `hint` |
| `default` | Valor no `config_pkg` padrão; sem a chave, `false` |
| `comment`, `generated_comment` | Comentário da declaração, e o do pacote gerado quando difere; `{Nome}` vira a constante daquela linha |
| `rank`, `map_rank` | Posição no nome de um perfil e no `-march`, e no pacote do mapa |
| `matrix` | A extensão está na matriz de perfis do `Core` |
| `march` | Extensão fora da matriz que também entra no `-march` |
| `optional` | Pode vir como extra quando a matriz do projeto não a lista |
| `isa` | Entra no `isa_string`; sem a chave, `true` |
| `letter` | Letra do `misa` e do nome da base |
| `hidden_by` | Extensão que esconde esta no `isa_string` |
| `implies` | O que ela liga |
| `folder` | Pasta em `src/` do `Core`; as fontes são os arquivos `.vhd` dela |
| `uses` | Componentes que a pasta exige |
| `boot` | Ordem do fragmento `boot.inc`, quando há |
| `planned` | A extensão não tem hardware: a constante é declarada, e nada a oferece |
| `group` | A linha nomeia o conjunto de `implies`, e com todo ele ligado o perfil usa o nome do grupo |
| `misa` | Letra do bit do `misa` que a linha liga sem entrar no nome da base |
| `derived` | Constante que o `misa` e o `isa_string` usam no lugar de `constant` |

A chave `shared_folders` cobre a pasta do `Core` que não tem linha, porque sai de um parâmetro e não de uma extensão. Para cada uma, ela lista as pastas de extensão que o componente exige, e essas pastas não entram no `core`:

```yaml
shared_folders:
  Smpmp: [Smepmp]
```

A lista `rules` diz o que cada combinação exige. Com qualquer extensão de `when` ligada, todas as de `requires` também estão. Cada regra é um `assert` do `check_config`, e o Tools a confere ao montar o pacote de uma plataforma.

A lista `riscv_profiles` da mesma tabela diz o que cada perfil RISC-V obriga: `xlen`, `base` e `requires`. Dela saem a conferência de `core.riscv_profile` ([memory_map](memory_map.md)) e os `assert` de `ISA_PROFILE` no `config_pkg`.

Uma linha com `planned: true` fica fora da matriz de perfis, do bloco `core`, dos extras e do `--set`, e o `config_pkg` a traz sempre `false`. Quem entrega o hardware apaga a chave, e uma extensão com hardware não pode ligar uma sem.

A lista `parameters` declara as constantes que escolhem um circuito, um tamanho ou um recurso (`MUL_IMPL`, `PRIV_PMP_ENTRIES`, `DBG_TRACE`).

| Chave | Significado |
| :--- | :--- |
| `name` | Nome da constante |
| `type` | Tipo enumerado; `boolean` para um que liga ou desliga, sem `values`; sem a chave, número |
| `values`, `default`, `comment` | Valores aceitos, valor no pacote padrão e comentário da declaração |
| `planned` | Sem hardware: o `--set` não o aceita, e o `config_pkg` só o traz no padrão |
| `planned_values` | Valores declarados no tipo mas recusados |

Cada item de `parameter_rules` recusa uma combinação, e vira um `assert` do `check_config`.

| Chave | Significado |
| :--- | :--- |
| `parameter` | Parâmetro ou constante de extensão, ou uma lista deles, o que dá uma regra por nome |
| `is` | Valores com que a regra se aplica; sem a chave, um parâmetro fora do padrão ou uma extensão ligada |
| `also` | Outras condições para a regra se aplicar |
| `needs` | O que tem de valer; cada nome com uma lista de valores aceitos ou `{not: [..]}` |
| `not_on` | Alvos (`target` da plataforma) que recusam a combinação; só o Tools confere |
| `message` | Mensagem do Tools e do `assert`; `{parameter}` vira o nome |

Um item de `riscv_profiles` pode ter `parameters`, com os valores que cada parâmetro aceita naquele perfil:

```yaml
riscv_profiles:
  - name: Exemplo32
    xlen: 32
    base: I
    requires: [Zicsr]
    parameters: {PRIV_PMP_ENTRIES: [16, 64]}
```

## 2. O que sai dela

| Repositório | Arquivo | Conteúdo |
| :--- | :--- | :--- |
| `Common-Components` | `src/config_pkg.vhd` | Declarações, `isa_string` e `check_config` das extensões |
| `Core` | `paths.yaml` e `profiles/` | Componentes, fontes e a matriz de perfis |
| `Core` | `formal/netlist.py` e `formal/configs.yaml` | Decodificadores da prova do `decode_hub` |
| `Core` | `tests/boot/check.S` | `#include` dos fragmentos de boot |
| `Core` | `src/Zicsr/csr_value_consts.vhd` | Bits do `misa` |
| `Platform` | `src/boot/boot_core.S` | `#include` dos fragmentos de boot |

Dentro do Tools, as listas de `-march`, de perfil, de extras e o `config_pkg` gerado leem a mesma tabela. Os pacotes `*_consts.vhd` e `*_pkg.vhd` de uma pasta entram no componente `constants`, e os demais arquivos no componente da extensão.

## 3. Uso

```bash
riscv-tools --root . extensions           # falha se algum arquivo está desatualizado
riscv-tools --root . extensions --write   # reescreve os desatualizados
```

`--table ARQUIVO` usa outra tabela no lugar da que acompanha o pacote.

A comparação ignora o alinhamento com espaços, e um arquivo em dia não é tocado. Uma fonte nova entra no fim da lista, ou antes de quem a usa.

O decodificador de uma extensão nova ainda precisa ser instanciado no `decode_hub` e testado, o que não sai da tabela.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
