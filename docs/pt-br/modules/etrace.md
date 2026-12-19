# `etrace`

Decodifica a *Efficient Trace for RISC-V* (E-Trace) 2.1, de instruções e de dados. O comando é o `trace decode` do [trace_common](trace_common.md), que também configura e coleta o trace; este documento descreve o que é próprio da E-Trace.

## 1. O que é decodificado

| Parte | Conteúdo |
| :--- | :--- |
| Envelope | *Unformatted Trace & Diagnostic Data Packet Encapsulation* 1.0, com `srcID`, carimbo de tempo, campo `type`, pacotes nulos e sequência de sincronização. |
| Instruções | Formatos 0 a 3: endereço inteiro ou em diferença, mapa de desvios, trap, contexto, apoio, contagem do preditor e índice do cache de destinos. |
| Modos opcionais | Exceção implícita, saltos inferíveis em sequência, retorno implícito com `irets`, preditor de desvios e cache de destinos. |
| Dados | Loads, stores, acessos múltiplos (`Zcmp`), atômicas, falha de *compare-and-swap*, CSRs e load dividido em pedido e resposta. |

O `irdepth` da versão 2.0, que a extensão de retorno implícito substitui, é recusado. Cada acesso de uma instrução com vários sai num pacote próprio, com o mesmo corpo de um load ou store. Um trace que não casa com o programa encerra o comando com o número do pacote.

Os saltos `cm.jt` e `cm.jalt` são inferíveis: a RHTI os trata como saltos diretos, com a tabela estática e lida do ELF.

Um pacote com `irreport` para no retorno previsto de número `irets`. Com a pilha de retorno vazia, a parada é provisória: um pacote de endereço em seguida faz o caminho continuar até o retorno não previsto, que volta ao mesmo endereço, como numa recursão mais funda que a pilha. Um trap logo depois desse retorno não previsto não se distingue pelos pacotes, e o caminho para no retorno previsto.

## 2. Parâmetros

Os tamanhos e os modos vêm, nesta ordem, do `platform.yaml`, do pacote de apoio gravado no trace e das opções. O pacote de apoio não informa os tamanhos abaixo, então eles vêm da plataforma ou do padrão, salvo opção em contrário. Dele saem também os modos do trace de dados (`mmacas_ext`, `noaddr`, `nodata`, `full_daddress` e `full_data`).

| Opção | Padrão |
| :--- | :--- |
| `address-width` | largura do ELF |
| `address-lsb` | 1 com a extensão `Zca` em `core.extensions` ou sem `--platform`; 2 sem ela |
| `privilege-width` | 2 |
| `ecause-width` | 5 |
| `context-width` | `DBG_TRACE_CONTEXT_BITS` da plataforma (0) |

Cada opção entra como `--option CHAVE=VALOR`.

| Opção | Quando usar |
| :--- | :--- |
| `trap-vector=<mtvec>` | Exceção implícita ligada. |
| `jvt=<endereço>` | O programa usa `cm.jt` ou `cm.jalt` e o ELF não tem o símbolo `__jvt_base$`. |
| `source-bits`, `source` | Vários codificadores no mesmo fluxo; `source` escolhe um. |
| `time-bytes` | O envelope tem carimbo de tempo; sem a opção, um pacote com carimbo é recusado. |
| `type-bits` | Largura do campo `type`; 1 com `DBG_TRACE_DATA`. |
| `wrapped=true` | A RAM deu a volta; a leitura começa na primeira sincronização. |
| `no-address`, `no-data` | O trace de dados foi configurado sem endereços ou sem valores. |
| `data-format-width`, `lrid-width` | Largura do `format` dos pacotes de dados (2) e do identificador de load dividido (0). |
| `legacy-data=true` | Cabeçalho de dados da versão 2.0. |
| `full-daddress=true`, `full-data=true` | Endereços ou valores de dados sempre inteiros. |
| `reference-support=true` | Pacote de apoio do modelo de referência da especificação. |

```bash
uv run riscv-tools trace decode --platform platform.yaml --elf programa.elf --input trace.bin --option trap-vector=0x80000101
```

## 3. Validação

| Referência independente | O que confere |
| :--- | :--- |
| Codificador Python do repositório `riscv-trace-spec`, sobre a execução de um programa no Spike | Instruções no modo básico, com endereço em diferença e inteiro, traps e interrupções; loads e stores do trace de dados. |
| Vetores do `riscv-etrace`, em Rust | Fluxo, traps, saltos em sequência e retorno implícito. |

O preditor de desvios, o cache de destinos, a exceção implícita e os pacotes de CSR, de atômicas e de load dividido são conferidos só contra o texto da especificação.

## 4. Testes

| Teste | O que confere |
| :--- | :--- |
| `tests/test_etrace.py` | Os vetores do `riscv-etrace`, os pacotes, o envelope, o preditor, a pilha, o cache e o trace de dados. |
| `tests/test_etrace_reference.py` | O caminho e os acessos decodificados de fluxos gravados pelo codificador de referência. |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
