# `fit_estimate`

Estima se um perfil cabe numa placa e julga o resultado. A estimativa soma o custo de cada bloco do perfil com a tabela de calibração da família (um arquivo de dados, substituível); a mesma política julga a estimativa e o relatório do ajuste do Quartus.

## 1. Política

As constantes são do Tools e não há opção para forçar o resultado.

| Utilização $u$ de um recurso | Resultado |
| :--- | :--- |
| $u \le 0{,}85$ | passa |
| $0{,}85 < u \le 1{,}00$ | aviso (a estimativa erra algumas unidades percentuais; só o ajuste decide) |
| $u > 1{,}00$ | erro |

A lógica estimada só falha quando a família está validada, isto é, o erro máximo de validação da tabela é de até 10 %. Antes disso o resultado é o aviso V18 e o ajuste decide. As memórias em lógica (seção 2.1) são a exceção, porque o que elas não deixam caber é erro mesmo sem tabela validada.

## 2. Mensagens

| Regra | Origem | Gravidade |
| :--- | :--- | :--- |
| V11 | blocos de memória de dados da memória emulada e das caches acima do orçamento, ou blocos MLAB das memórias em lógica acima dos disponíveis | erro; aviso entre 85 % e 100 % |
| V12 | lógica estimada, ou a das memórias em lógica, acima da capacidade | erro |
| V13 | lógica estimada entre 85 % e 100 % | aviso |
| V14 | relatório do ajuste estoura recursos; todos são listados de uma vez (lógica, bits e blocos de memória de dados, multiplicadores, PLLs, pinos) | erro; aviso na faixa de 85 % a 100 % |
| V18 | família sem calibração, ou coeficiente sem medida | aviso |

### 2.1. As memórias em lógica

Os blocos de uma memória de 32 bits contam só $2^{\lfloor \log_2 b_{bloco} \rfloor}$ bits de cada bloco. Uma memória `storage: lut` de $s$ bytes não conta bloco e custa o que segue, medido no ajuste do Quartus com a memória sozinha.

| Memória | ALM (Cyclone V) | LE (sem MLAB) | Blocos MLAB |
| :--- | :--- | :--- | :--- |
| Primeira de instruções | 16 por bloco MLAB | 212 por kbit (duas ROMs) | $4 \lceil s / 128 \rceil$ |
| Dados | 14 por bloco MLAB | 1,3 por bit | $4 \lceil s / 128 \rceil$ |
| Outras de instruções e BOOT_MEMORY (memória de instruções, pior caso) | 21,1 por kbit | 106 por kbit | nenhum |

Os blocos MLAB disponíveis são tomados como 23 para cada mil ALM, um pouco abaixo dos 484 da 5CEBA4.

## 3. Tabela de calibração

`boards/calibration/<família>.yaml`, no repositório `Platform`, traz a unidade (`alm` ou `le`), os coeficientes, o erro (`rms_pct`, `max_pct`, perfis de validação e `map_to_fit_ratio`) e o Fmax por grau. Um coeficiente `null` é uma medida ainda não feita e faz o estimador emitir V18. As chaves de extensões, extras, periféricos e controladores vêm do vocabulário dos catálogos, e uma chave fora dele é recusada.

O custo lógico estimado é

$$ \hat{L} = r \left( L_{nucleo} + \sum_e L_e + L_{hpm}(n, w) + \sum_c L_c(s_c) + \sum_p L_p + \sum_b L_b + g N_{glue} \right) + L_{lut} $$

com $L_{hpm} = a_0 + a_1 n + a_2 n w$, $L_c = c_0 + c_1 s_c$ e $r$ a razão entre o ajuste e a síntese (`map_to_fit_ratio`, 1 quando não medida). O termo $g$ é o coeficiente `per_block_glue`, $N_{glue}$ são os blocos das memórias emuladas e de palavras, e $L_{lut}$ é a lógica das memórias em lógica. Os blocos de memória de dados são

$$ N_{blocos} = \sum_m \left\lceil \frac{8 s_m}{b_{bloco}} \right\rceil + N_{caches} + N_{regs} $$

As implicações da ISA valem na função `terms`: Zicntr e Zihpm implicam Zicsr, M implica Zmmul, e Sscofpmf exige Zihpm e interrupções. A calibração usa a mesma função para ajustar, de modo que o ajuste e a estimativa não divergem.

Cada kind externo da plataforma (seção 9.6 de [memory_map](memory_map.md)) soma o termo `peripherals.<ENTIDADE>`, com o nome da entidade de `Peripherals` em maiúsculas (`PS2_KEYBOARD`, `LTC2308`, `HDMI_TX`). A tabela da família pode listá-lo com `null` ou nem citá-lo, e as duas formas são "sem medição", um aviso V18 que nomeia o termo e não um erro. Um termo conta uma vez por entidade, mesmo com duas instâncias, até haver medida.

## 4. Funções

| Função | Faz |
| :--- | :--- |
| `estimate(spec, tabela, capacidade, placa)` | blocos, lógica e as mensagens V11, V12, V13 e V18 |
| `terms(spec, bits_por_bloco)` | valor de cada termo do modelo para um perfil |
| `estimate_logic(spec, tabela, bits_por_bloco)` | soma dos termos com coeficiente e a lista dos que não têm |
| `blocks_needed(spec, bits_por_bloco)` | blocos de memória de dados do perfil |
| `report_findings(uso, capacidade)` | V14 a partir do relatório do ajuste |
| `classify(usado, total)` | aplica a política |
| `capacity_from_resources(mapa)`, `load_capacity(arquivo)` | capacidades a partir do `resources` de um `board.yaml` |
| `load_table(arquivo, vocabulário)`, `table_from_mapping`, `empty_table` | tabela de calibração |

O `ProfileSpec` reúne o que a estimativa lê em seis grupos: `isa` (`IsaSpec`, com `base`, `extensions` e `extras`), `hpm` (`HpmSpec`, com `counters` e `width`), `caches` (`CacheSpec`, com `icache_kbit` e `dcache_kbit`), `peripherals`, `backends` e `memories` (`MemorySpec`, com `emulated_bytes`, `register_blocks`, `word_bytes` e `lut_memories`). Todos têm valor padrão vazio.

## 5. Comando

```bash
riscv-tools --root <Insper-RISC-V> check-fit --reports <pasta com *.fit.summary> --board Platform/boards/<placa>/board.yaml
```

Lista todos os recursos que passam da capacidade, sai com status 1 quando há erro e com status 2 quando os relatórios ou a placa não podem ser lidos.

## 6. Testes

`tests/test_fit_estimate.py` cobre os limiares, a ausência de opção de forçar, as implicações da ISA, a soma sobre tabelas fictícias, cada mensagem V11 a V14 e V18, a tabela vazia, a validação do vocabulário e o comando `check-fit`.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
