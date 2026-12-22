# `profiles`

Lista todos os perfis válidos de um core a partir de uma especificação. Um perfil é um conjunto de extensões opcionais sobre a ISA base, e escrever a lista à mão deixa passar uma combinação impossível: M junto com Zmmul, ou um contador de desempenho (Zihpm) sem os CSRs (Zicsr). A especificação declara as extensões e as regras entre elas, e este módulo gera as combinações que obedecem a todas.

## 1. Especificação

Sem seção no `config.yaml`: um arquivo YAML é passado com `--spec`. Dois formatos declaram os mesmos perfis. O formato com letra dá à base nenhuma letra e declara I e E como extensões.

```yaml
base: rv32                        # nome do perfil sem nenhuma letra
extensions:                       # a ordem é a ordem dos tokens do nome
  - {name: I,        base_letter: i}
  - {name: E,        config_key: RVE, base_letter: e}
  - {name: Zicsr,    config_key: ISA_ZICSR}
  - {name: Zifencei, config_key: ISA_ZIFENCEI}
  - {name: Zmmul,    config_key: ISA_ZMMUL}
  - {name: M,        config_key: ISA_M, base_letter: m}
  - {name: Zicclsm,  config_key: ISA_ZICCLSM, absent_token: nozicclsm}
mutually_exclusive:               # no máximo uma extensão de cada grupo
  - [I, E]
  - [M, Zmmul]
requires_any:                     # pelo menos uma extensão de cada grupo
  - [I, E]
```

O formato com lista de bases põe a constante da base (`RVE`) em `config` de cada base.

```yaml
bases:                            # nome do perfil sem nenhuma extensão
  - {name: rv32i, config: {RVE: false}}
  - {name: rv32e, config: {RVE: true}}
extensions:
  - {name: Zicsr,    config_key: ISA_ZICSR}
  - {name: M,        config_key: ISA_M, base_letter: m}
```

Os dois formatos dão os mesmos nomes de perfil (`rv32i`, `rv32im`, `rv32e`, `rv32em_zicsr`, ...) e os mesmos generics para cada um.

| Campo da extensão | Efeito |
| :--- | :--- |
| `config_key` | Nome da constante do `config_pkg` que liga a extensão; opcional quando a extensão tem `base_letter` |
| `base_letter` | Letra que entra no nome da base (`rv32` com `i` vira `rv32i`, e com `m` depois dela `rv32im`) |
| `absent_token` | A extensão vale por padrão: o nome dela não aparece enquanto ela está presente, e o token entra quando ela falta |
| `implies` | Constantes do `config_pkg` que a extensão também liga, em maiúsculas |
| `group` | A extensão nomeia o conjunto de `implies`: uma combinação que o completa sem ela não é um perfil |

As letras do nome seguem a ordem das extensões. Cada base se combina com todos os conjuntos válidos de extensões, e as constantes de `config` da base entram no perfil antes dos das extensões. Uma especificação de uma base só pode escrever `base: rv32i` no lugar de `bases`. Os perfis saem base por base, na ordem da especificação.

Uma extensão sem `base_letter` nem `absent_token` acrescenta `_<nome em minúsculas>` ao nome do perfil. Uma regra que cita uma extensão que não está na lista, um nome repetido ou uma extensão sem `config_key` nem `base_letter` falha ao ler a especificação. Um nome que as regras excluem, como `rv32` quando `requires_any` exige I ou E, não é um perfil.

A exclusão entre M e Zmmul, ou entre Zicsr e os contadores, é de nomeação: cada combinação tem um só nome. O `config_pkg` de um perfil liga o que a extensão escolhida contém ([config_package](config_package.md)).

## 2. Uso

```bash
uv run riscv-tools profiles --spec profiles/matrix.yaml                    # um nome por linha
uv run riscv-tools profiles --spec profiles/matrix.yaml --format generics  # nome e flags -g do GHDL
uv run riscv-tools profiles --spec profiles/matrix.yaml --format json      # nome, extensões e generics
```

Dentro de cada base, os perfis saem ordenados pelo número de extensões e, em empate, pela ordem delas na especificação.

O número de perfis dobra a cada extensão. Com `--sample N` o comando imprime no máximo `N` perfis, sempre os mesmos, conferidos pelas regras sem listar todos: cada base sozinha e cada extensão sozinha vêm primeiro, depois combinações espalhadas pelo espaço. A leitura de uma plataforma também confere só o perfil pedido.

```bash
uv run riscv-tools profiles --spec profiles/matrix.yaml --format generics --sample 96
```

## 3. Testes

| Comportamento verificado |
| :--- |
| Uma base com seis extensões dá trinta e seis perfis com nomes distintos |
| Nenhum perfil tem M e Zmmul juntos, nem Zicsr e Zicntr |
| O Zicntr liga o generic do Zicsr sem citá-lo no nome |
| Uma extensão ausente com `absent_token` acrescenta o token ao nome |
| Duas bases tomam sessenta combinações cada, todas com nomes distintos |
| Só o nome da base muda de `rv32i` para `rv32e` |
| Os perfis da primeira base vêm antes dos da segunda |
| Uma especificação dá `base` ou `bases`, nunca os dois |
| Um nome de base repetido falha |
| O formato com letra dá os mesmos 120 nomes e generics do formato com lista de bases |
| A saída `generics` traz as mesmas flags nos dois formatos |
| A saída `json` lista os mesmos nomes e generics nos dois formatos |
| Todo perfil tem exatamente um entre I e E, e `rve` acompanha o E |
| Sem `requires_any` existe o perfil `rv32`, sem nenhuma das duas letras |
| Sem a exclusão existe o perfil `rv32ie`, com as duas letras |
| A extensão I não acrescenta generic ao perfil |
| Uma extensão sem `config_key` nem `base_letter` falha |
| Um nome é conferido pelas regras, e um conjunto que completa um grupo só vale pelo nome do grupo |
| A amostra é sempre a mesma, só tem perfis válidos e traz cada extensão sozinha |
| As escolhas que mudam a biblioteca (M, Zmmul e B) dão seis perfis por base, e cada um cai na biblioteca medida |
| O `check-multilib --all` confere uma amostra da matriz, não as centenas de milhares de perfis |
| A letra da base acompanha a letra do nome no formato com letra |
| Um nome sem `i` nem `e` não é um perfil |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
