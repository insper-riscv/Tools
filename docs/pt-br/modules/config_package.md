# `config_package`

🌐 [Português](config_package.md) · [English](../../en/modules/config_package.md)

Gera o pacote VHDL `config_pkg` com as constantes da plataforma e as variantes dele.

## 1. O `config_pkg`

### 1.1. Conteúdo

O `config_pkg` é o pacote VHDL de constantes de uma plataforma, escrito a partir do `platform.yaml`. Tem o contrato do pacote padrão do Common-Components (`src/config_pkg.vhd`), com o mesmo nome de unidade, as mesmas constantes, tipos e funções, e só os valores mudam, então a versão gerada ocupa o lugar dele na lista de fontes. Com os valores padrão (RV32I com Zicclsm, 32 bits de endereço, sem periféricos) o texto é idêntico ao do Common-Components, exceto o cabeçalho de geração e a janela das caches. É um pacote de constantes, e não genérico, porque o Quartus Lite recusa o pacote genérico.

| Grupo | Constantes |
| :--- | :--- |
| Base e larguras | `RV64`, `RVE`, `ADDR_BITS`, `XLEN`, `REG_BITS`, `NUM_REGS` e os subtipos `word_st`, `reg_st`, `addr_st` e `map_addr_st` |
| Sistema de memória | `MEM_INSTR_ON_BUS`, `MEM_DATA_ON_BUS`, `MEM_L1I` e `MEM_L1D` |
| Extensões | Uma constante por linha da [tabela de extensões](extensions.md), como `ISA_<EXTENSÃO>` e `PRIV_*` |
| Divisão do chip | `INSTR_WINDOW_KIB` e, por região, `<R>_CHIP_OFFSET`, `<R>_CHIP_LOW_BITS`, `<R>_CHIP_ALIGNED` e `<R>_CHIP_HIGH`, só quando a plataforma declara `offset` (seção 2.5 de [`memory_choice`](memory_choice.md)) |
| Memória | `BOOT_MEMORY_BITS`, `BOOT_MEMORY_BASE` e `BOOT_MEMORY_END` (de 0 a $2^{\text{BOOT\_MEMORY\_BITS}}$), `INSTR_BASE`, `INSTR_END`, `DATA_BASE` e `DATA_END` no tipo `map_addr_st`, e `MEM_L1I_WINDOW_BITS` e `MEM_L1D_WINDOW_BITS` |
| Compostas | `CAP_COUNTERS` (`ISA_ZICNTR or ISA_ZIHPM`) e `CAP_B` (`ISA_ZBA and ISA_ZBB and ISA_ZBS`) |
| Funções | `isa_string`, o texto da ISA (`rv32im_zicsr_zicntr`), e `check_config`, que falha na elaboração se uma dependência entre constantes não vale |

O `map_addr_st` é `unsigned(ADDR_BITS downto 0)`, com um bit a mais para representar o fim exclusivo $2^{\text{ADDR\_BITS}}$. Cada endereço sai como `resize(unsigned'(x"..."), ADDR_BITS + 1)`, com os dígitos hexadecimais que `ADDR_BITS` pede (oito com 32 bits), de modo que a largura vale também abaixo e acima de 32 bits. `MEM_INSTR_ON_BUS` e `MEM_DATA_ON_BUS` dizem que a memória é alcançada pelo barramento, e são o `on_bus` de `instructions` e de `data` da plataforma. As duas janelas das caches valem a largura da janela da tag da seção 2.1 de [`memory_choice`](memory_choice.md). O pacote não tem constantes dos periféricos do SoC (UART, display, chaves, botões, controlador da memória de instruções), nem `EXT_BASE`, `PERIPH_BASE` e `STRICT_PERIPH`, que ficam no pacote do mapa.

A `check_config` confere que os contadores, as interrupções e as falhas de acesso têm `Zicsr`, que a `Sscofpmf` tem `Zihpm` e interrupções, que `ADDR_BITS` vai até `XLEN` (o núcleo não tem MMU, então o endereço efetivo nunca passa de `XLEN` bits), que a cache de instruções exige `MEM_INSTR_ON_BUS` e a de dados exige `MEM_DATA_ON_BUS`, e a ordem da BOOT_MEMORY, da memória de instruções e da memória de dados dentro de $2^{\text{ADDR\_BITS}}$. As entidades a chamam uma vez, num `if check_config generate`.

As escolhas que o pacote espelha formam o `Config`, em quatro grupos: `base` (`BaseChoice`, com `is_64`, `is_e` e `address_bits`), `flags`, `bus` (`BusChoice`, com `flash_on_bus`, `ram_on_bus` e `cache_window_bits`) e `memory` (`MemoryChoice`, com `boot_bits`, `addresses`, `windows` e `sizes`).

O `config_pkg` é fiel à ISA: a extensão escolhida liga as que ela contém ou exige, inclusive quando uma variante de `--set` escreve o contrário.

| Escolha | Liga |
| :--- | :--- |
| `ISA_M` | `ISA_ZMMUL` |
| `ISA_ZICNTR` | `ISA_ZICSR` |
| `ISA_ZIHPM` | `ISA_ZICSR` |
| `ISA_B` | `ISA_ZBA`, `ISA_ZBB`, `ISA_ZBS` |
| `ISA_ZBC` | `ISA_ZBKC` |
| `ISA_C`, `ISA_ZCB`, `ISA_ZCMP`, `ISA_ZCMOP` | `ISA_ZCA` |
| `ISA_ZCMT` | `ISA_ZCA`, `ISA_ZICSR` |
| `ISA_ZCE` | `ISA_ZCA`, `ISA_ZCB`, `ISA_ZCMP`, `ISA_ZCMT`, `ISA_ZICSR` |
| `ISA_ZCLSD` | `ISA_ZILSD`, `ISA_ZCA` |

O nome do perfil e o `isa_string` não mudam, e `rv32im` continua `rv32im`. O pacote do mapa leva os mesmos valores, porque o `check-memory-map` compara os dois.

Cada `assert` da `check_config` tem uma recusa no Tools antes de qualquer arquivo, com uma exceção. O `--profile` de uma base sem `Zicsr` sobre uma plataforma que lista `Interrupts` ou `AccessFaults` não é recusado, porque os extras da plataforma sobrevivem à troca do perfil. O pacote sai com `PRIV_M_INTERRUPTS` ou `PRIV_ACCESS_FAULTS` verdadeiro e `ISA_ZICSR` falso, e a `check_config` falha na elaboração se quem o usa não desligar esses extras.

| `assert` da `check_config` | Recusa do Tools |
| :--- | :--- |
| Zicntr e Zihpm exigem Zicsr | Não ocorre, porque o Tools liga o Zicsr |
| Interrupções e falhas de acesso exigem Zicsr | Na leitura da plataforma e nas variantes de `--set` (seção 1.3 de [`core_map`](core_map.md)), com a exceção do `--profile` |
| Sscofpmf exige Zihpm e interrupções | No perfil da plataforma e nas variantes de `--set` |
| Sdext exige Zicsr | No bloco `core` e nas variantes de `--set` |
| `ADDR_BITS` até `XLEN` | V-A1 e V-A2 |
| `ADDR_BITS` dentro do limite do PMP | V-A7 |
| `BOOT_MEMORY_BITS` menor que `ADDR_BITS` | V-A3 com V-M2 e V-M3 |
| BOOT_MEMORY no endereço 0 e antes da memória de instruções | V-M1 e V-M2, com V-B1 para o tamanho em potência de dois |
| Memórias de instruções e de dados em ordem, com tamanho positivo e dentro do espaço | V-M3, V-M4 e V-M5 |
| Cache exige a memória no barramento | V-C1 e V-C2 |

### 1.2. Gerar junto com o mapa

A chave `generate.config_pkg` pede o arquivo, e o `generate-memory-map` o escreve (e o `--check` o compara) com os demais.

```yaml
generate:
  vhdl: {path: rtl/map_pkg.vhd, package: map_pkg, instr: INSTR, data: DATA}
  config_pkg: {path: rtl/config_pkg.vhd}
```

Uma plataforma sem a chave não gera o pacote, e seus arquivos não mudam.

### 1.3. Divisão com o pacote do mapa

O `config_pkg` fica ao lado do pacote do mapa. As constantes que os dois trazem têm de concordar. O `check-memory-map` também compara todas as constantes do arquivo em disco com as que o Tools escreveria e acusa um `config_pkg` velho, com os nomes das que faltam, sobram ou mudaram.

| Constante do `*_map_pkg` | Constante do `config_pkg` |
| :--- | :--- |
| `RVE` | `RVE` |
| `ISA_<EXTENSÃO>`, `MEM_INSTR_ON_BUS`, `MEM_DATA_ON_BUS`, `MEM_L1I`, `MEM_L1D`, `BOOT_MEMORY_BITS`, `MEM_L1I_WINDOW_BITS`, `MEM_L1D_WINDOW_BITS` | A mesma |
| `INSTR_BASE_KIB`, `INSTR_END_KIB`, `DATA_BASE_KIB`, `DATA_END_KIB` | `INSTR_BASE`, `INSTR_END`, `DATA_BASE`, `DATA_END`, em bytes |

Só o pacote do mapa tem `BOOT_MEMORY_SIZE_BYTES`, as `*_STORAGE_BYTES`, `DATA_LAST_PAGE`, os tamanhos das caches, `PERIPH_COUNT`, `STRICT_PERIPH`, as tabelas `PERIPH_BASES` e `PERIPH_MASKS`, `<NOME>_BASE` e `<NOME>_INDEX` de cada periférico e as constantes do CLINT, do PLIC e do clock da SDRAM. Só o `config_pkg` tem a base e as larguras, os tipos, as compostas, as constantes dos periféricos do núcleo e as funções. O pacote do mapa usa `addr_st` e `ADDR_BITS` do `config_pkg`, então o `config_pkg` vem antes dele na ordem de compilação. Um pacote do mapa não escreve um valor em KiB que não cabe num `natural`, nem a última página da memória de dados acima de 32 bits.

Quando a plataforma pede os dois arquivos, o `check-memory-map` lê os dois no disco e falha com `config-pkg` para um arquivo ausente ou para uma constante com valores diferentes nos dois.

### 1.4. Variantes para a prova formal

O `generate-config-pkg` escreve o pacote de uma plataforma ou de uma variante dela, sem precisar de `--config`.

```bash
uv run riscv-tools --root <projeto> generate-config-pkg --platform src/platform/platform.yaml
uv run riscv-tools --root <projeto> generate-config-pkg --platform src/platform/platform.yaml \
    --set RV64=true --set ADDR_BITS=40 --output formal/config_rv64.vhd
```

| Opção | Efeito |
| :--- | :--- |
| `--platform` | O `platform.yaml` de que o pacote sai |
| `--set NOME=VALOR` | Troca `RV64`, `RVE` ou uma constante `ISA_`, `PRIV_` ou `MEM_` (`true` ou `false`) ou `ADDR_BITS` (inteiro). Aceita também um parâmetro do pacote sem a marca `planned` na tabela ([extensions](extensions.md)). A constante é uma das do pacote ([check_names](check_names.md)). |
| `--output` | Arquivo a escrever. Sem ele, o pacote vai para a saída padrão |

A variante é validada como uma plataforma própria, com V-A1 a V-A7 para o `ADDR_BITS` e o `RV64` dela, e os periféricos da metade superior do espaço vão para a metade superior da nova largura, no mesmo slot de 1/16 do espaço e no mesmo deslocamento dentro dele. Um nome que não é constante do pacote é um erro, e uma variante com `MEM_L1I` ou `MEM_L1D` sobre uma memória que não está no barramento também. O cabeçalho do arquivo lista a variante.

### 1.5. Lista de fontes

O `sources` mantém um só `config_pkg.vhd` na lista. Quando o arquivo do Common-Components e o gerado da plataforma aparecem, fica o gerado, na posição do padrão, de modo que toda unidade que o usa vem depois dele (ver [sources](sources.md)).

### 1.6. Plataformas que precisam declarar mais

Algumas plataformas precisam de uma declaração a mais para que o `config_pkg` gerado reflita a escolha delas.

| Caso | O que declarar |
| :--- | :--- |
| Interrupções sem `Zicsr` no perfil padrão (a `check_config` falha na elaboração) | Gerar a variante com `--set ISA_ZICSR=true`, ou ligar o `Zicsr` no perfil |
| Largura de endereço abaixo de 26 bits com caches | As janelas das caches nunca passam de `address_bits`, então a janela da tag é o espaço inteiro |

## 2. Testes

| Teste | O que verifica |
| :--- | :--- |
| `tests/test_config_pkg.py` | O `config_pkg` para 32, 24 e 40 bits, a base E, as variantes e o que elas recusam, as constantes dos periféricos do núcleo, `MEM_INSTR_ON_BUS` e `MEM_DATA_ON_BUS`, a regra de cache (V-C1 e V-C2), a ordem do mapa do núcleo (V-M), a escrita com o mapa e o `--check`, a coerência entre os dois pacotes, o comando e a prova de que o pacote do mapa e o `config_pkg` do DE0-CV não mudam. |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
