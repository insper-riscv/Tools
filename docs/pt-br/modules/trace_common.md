# `trace_common`

Configura o trace do processador, coleta o que o hardware gravou e reconstrói a execução até a linha do código-fonte. A E-Trace e a N-Trace usam as mesmas partes deste módulo; o que interpreta os pacotes de cada protocolo é o decodificador dele.

## 1. Parâmetros da plataforma

O trace que o hardware tem fica em `core.parameters` do `platform.yaml`. Os valores aceitos e os padrões são os da tabela de [extensões](extensions.md), com os nomes em maiúsculas. Um valor fora da faixa, ou uma combinação que as regras da tabela proíbem, é recusado.

| Constante | Valores | Padrão |
| :--- | :--- | :--- |
| `DBG_TRACE` | `true`, `false` | `false` |
| `DBG_TRACE_FORMAT` | `ETRACE`, `NTRACE` | `ETRACE` |
| `DBG_TRACE_DATA` | `true`, `false` | `false` |
| `DBG_TRACE_NTRACE_MODE` | `BTM`, `HTM`, `BOTH` | `BOTH` |
| `DBG_TRACE_SINK` | `RAM`, `PIB`, `ATB` (`SMEM` é recusado) | `RAM` |
| `DBG_TRACE_RAM_KB` | 0 ou potência de 2 até 1024 | 4 |
| `DBG_TRACE_PIB_WIDTH` | 0, 1, 2, 4, 8, 16, com 0 para o modo serial | 0 |
| `DBG_TRACE_CONNECTOR` | `NONE`, `MIPI20`, `MICTOR38` | `NONE` |
| `DBG_TRACE_RETURN_MODE` | `NONE`, `COUNTER`, `PARTIAL`, `FULL` | `NONE` |
| `DBG_TRACE_RETURN_STACK` | 0 a 7 | 0 |
| `DBG_TRACE_BPRED_BITS` | 0 a 7 | 0 |
| `DBG_TRACE_JTC_BITS` | 0 a 7 | 0 |
| `DBG_TRACE_TIME_BITS` | 0, 16, 32, 48 | 0 |
| `DBG_TRACE_CONTEXT_BITS` | 0, 32 (só na `ETRACE`) | 0 |

## 2. Configurar e coletar

Os comandos falam com o codificador, o funil e o destino pelos registradores da *Trace Control Interface* 1.0, através de um OpenOCD em execução (servidor Tcl, porta 6666). `--te-base` e `--sink-base` são os endereços base do codificador e do destino, sem sinal negativo, e `--port` vai de 1 a 65535. Com um funil entre eles, `configure` recebe `--funnel-base` e o liga, porque desligado ele descarta o trace. O `stop` recebe o mesmo `--funnel-base` para esvaziar o funil.

```bash
uv run riscv-tools trace configure --te-base 0x4000 --sink-base 0x5000 --platform platform.yaml
uv run riscv-tools trace start --te-base 0x4000 --sink-base 0x5000
uv run riscv-tools trace stop --te-base 0x4000 --sink-base 0x5000  # com funil, --funnel-base
uv run riscv-tools trace collect --te-base 0x4000 --sink-base 0x5000 --output trace.bin
```

| Comando | Efeito |
| :--- | :--- |
| `configure` | Acorda os componentes e escreve o protocolo e os modos da plataforma, com destino `RAM`, `PIB` ou `ATB`. No `PIB`, o modo sai de `DBG_TRACE_PIB_WIDTH` e o divisor não muda. Só a RAM é lida por `collect`. `--option` liga otimizações (`sequential-jump`, `repeated-history`, `all-jumps` e `extend-address`, com `true` ou `false`) e escolhe `mode=btm` ou `mode=htm` na N-Trace. |
| `start` | Liga o destino, o codificador e o trace de instruções. Com `--stop-on-wrap`, o trace para quando a RAM enche. |
| `stop` | Desliga o trace e espera o que está em trânsito. Com `--funnel-base`, esvazia o funil antes de desligar o destino e o deixa ligado para um novo `start`. |
| `collect` | Grava o conteúdo da RAM, do byte mais antigo ao mais novo, e avisa se o começo se perdeu. |

Os quatro comandos acham o servidor Tcl do OpenOCD por `--host` (padrão `localhost`) e `--port` (padrão 6666).

## 3. Decodificar

```bash
uv run riscv-tools trace decode --platform platform.yaml --elf programa.elf --input trace.bin
```

| Opção | Efeito |
| :--- | :--- |
| `--protocol` | Troca o protocolo da plataforma. |
| `--format json` | Um objeto JSON por linha; as instruções têm `pc` e `insn`, que o [trace_compare](trace_compare.md) lê, além de `file`, `line` e `function`. |
| `--addr2line` | O `addr2line` da toolchain; o padrão é `riscv32-unknown-elf-addr2line`. |
| `--option CHAVE=VALOR` | Opção do decodificador do protocolo; pode repetir. |

A arquitetura do programa vem da seção `.riscv.attributes`, e a tabela de saltos do `Zcmt` pode estar no código ou nos dados só de leitura do ELF.

O programa é compilado com `-g`. Sem a informação de depuração, o arquivo sai como `??`. O status `2` indica arquivo, parâmetro ou alvo inválido.

## 4. Testes

| Teste | O que confere |
| :--- | :--- |
| `tests/test_trace_common.py` | A classificação das instruções, o ELF, os parâmetros, os registradores de configuração e coleta, o servidor Tcl e a saída. |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
