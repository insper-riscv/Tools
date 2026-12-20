# `trace_compare`

Compara, instrução a instrução, o que o Spike retirou com o que o projeto retirou, e aponta a primeira divergência. Serve para separar defeito de hardware de defeito de software: o Spike é a referência da ISA, então a primeira instrução em que o projeto discorda dele é onde procurar.

## 1. Como usar

```bash
uv run riscv-tools trace-compare --spike-log spike.log --hw-trace hw.jsonl
uv run riscv-tools trace-compare --spike-log spike.log --hw-trace hw.jsonl \
    --mask-csr time,mcycle --mask-mmio 0x10000000:0x1000 --mask-interrupts
```

O Spike grava o log com `-l --log=spike.log --log-commits`; `trace_compare.record_spike` roda um ELF assim, pelo mesmo caminho do [spike_run](spike_run.md). `--hart N` escolhe o hart cujas linhas são lidas no log do Spike (padrão `0`).

| Status | Significado |
| :--- | :--- |
| `0` | Os traces concordam. |
| `1` | Há divergência; o relatório a descreve. |
| `2` | Arquivo ausente ou malformado, ou máscara inválida. |

`--format json` troca o relatório de texto por um objeto com `agree`, `matched`, `masked`, `hw_extra` e, numa divergência, `divergence` (índice, campo, nota e os dois registros).

## 2. Formato do trace do projeto

JSON Lines, um objeto por instrução retirada, na ordem de retirada. Números são inteiros ou textos `"0x..."`; o que falta é "nenhum". Uma linha com `event` e sem `pc` nem `insn`, como as de contexto e de trap do `trace decode`, não retira instrução e é pulada.

| Campo | Significado |
| :--- | :--- |
| `pc`, `insn` | Endereço e codificação (obrigatórios; uma instrução comprimida mantém os 16 bits). |
| `rd`, `rd_value` | Registrador destino e valor escrito; `rd` 0 ou ausente é "não escreve". |
| `mem` | `{"op": "r" ou "w", "addr": byte, "size": 1, 2, 4 ou 8, "value": só na escrita}`; `op` é obrigatório. |
| `event` | `"trap"` numa instrução que trapou (o Spike não a registra, então o comparador a pula e a conta); `"intr"` na primeira instrução de um tratador de interrupção. |

`--hw-format rvfi` lê o arquivo que o testbench do Core escreve (ver `docs/pt-br/pipeline/TRACE.md` no repositório do Core): uma linha por ciclo que retira ou trapa, 21 colunas separadas por um espaço, em hexadecimal minúsculo sem `0x`, na ordem `order valid insn trap halt intr mode ixl rs1_addr rs2_addr rs1_rdata rs2_rdata rd_addr rd_wdata pc_rdata pc_wdata mem_addr mem_rmask mem_wmask mem_rdata mem_wdata`. A conversão para os registros acima é:

| RVFI | Registro |
| :--- | :--- |
| `pc_rdata`, `insn` | `pc`, `insn`. |
| `rd_addr`, `rd_wdata` | `rd`, `rd_value`; `rd_addr` 0 significa que não escreve. |
| `mem_wmask` ou `mem_rmask` diferente de zero | `mem`: o tamanho é o número de bits da máscara, o valor é `mem_wdata` deslocado até o menor bit da máscara, só na escrita. |
| `trap` sem `valid` | `event` `"trap"`. |
| `intr` | `event` `"intr"`. |

## 3. O que é comparado

Em cada instrução, na ordem: `pc`, `insn`, `rd`, `rd_value` e o acesso à memória (tipo, tamanho, endereço e, na escrita, o valor). O relatório nomeia o primeiro campo que difere. Um trace do projeto mais curto que o do Spike é divergência `length`, salvo quando o resto do Spike é só a espera em laço do `tohost`. Instruções a mais do projeto depois do fim do Spike são contadas e só falham com `--strict-length`. A espera em laço não entra na contagem de instruções conferidas, e um registro pulado depois do fim não é instrução a mais. Quando o Spike registra vários acessos numa instrução (AMO, `cm.push`, `cm.pop`, acesso desalinhado), o do projeto precisa ser uma das escritas ou, sem escrita, uma das leituras.

## 4. Limites, mascarados por opção explícita

Alguns valores diferem sem ser defeito. Cada máscara é pedida pela pessoa e o relatório diz quantos valores deixou de comparar.

| Opção | O que deixa de ser comparado |
| :--- | :--- |
| `--mask-csr NOMES` | O valor lido de CSRs (`time`, `cycle`, `instret`, `mcycle`, `minstret`, `mip`, ou um número), como o timer e os contadores. |
| `--mask-mmio BASE:TAM` | O valor de cargas numa faixa de periféricos que o Spike não tem. O Spike precisa receber a faixa como memória (`-m`), senão trapa no acesso. |
| `--mask-interrupts` | Os registros do tratador de cada interrupção assíncrona, do marcado `intr` até o `mret`. |

Um valor mascarado contamina os registradores que dependem dele: o endereço e o valor de acessos e o `rd_value` computados a partir dele também não são comparados e entram na contagem `derived`. Se um desvio lê um valor mascarado e o `pc` seguinte diverge, o relatório avisa na nota. Para instruções comprimidas os registradores lidos não são decodificados, então, havendo valor mascarado, todas as comparações dos valores são puladas (limite conhecido, nunca um falso defeito).

`mtime` e `mtimecmp` são lidos por carga: mascare a faixa do CLINT com `--mask-mmio`. Interrupções síncronas (ecall, exceções) acontecem nos dois lados e são comparadas.

## 5. Testes

| Teste | O que verifica |
| :--- | :--- |
| `tests/test_trace_compare.py::test_spike_log_reads_registers_memory_and_sizes` | O leitor do log do Spike: pc, codificação, registrador, acesso e tamanho. |
| `tests/test_trace_compare.py::test_first_divergence_names_the_field` | O primeiro campo que difere é nomeado. |
| `tests/test_trace_compare.py::test_store_value_and_load_address_are_compared` | Valor de escrita e endereço de carga. |
| `tests/test_trace_compare.py::test_a_design_that_stops_early_is_a_length_divergence` | Trace curto do projeto. |
| `tests/test_trace_compare.py::test_extra_records_fail_only_in_strict_length` | Instruções a mais depois do fim do Spike. |
| `tests/test_trace_compare.py::test_masked_csr_read_and_what_depends_on_it` | A máscara de CSR e a contaminação. |
| `tests/test_trace_compare.py::test_branch_on_a_masked_value_explains_the_pc_divergence` | A nota num desvio sobre valor mascarado. |
| `tests/test_trace_compare.py::test_masked_mmio_load_is_counted` | A máscara de periféricos. |
| `tests/test_trace_compare.py::test_interrupt_handler_is_skipped_up_to_mret` | A máscara de interrupções. |
| `tests/test_trace_compare.py::test_trapped_instruction_of_the_design_is_skipped` | O registro `trap` do projeto, que o Spike não tem, é pulado e contado. |
| `tests/test_trace_compare.py::test_rvfi_file_gives_register_access_and_events` | O leitor RVFI: registrador, tamanho e valor pela máscara, `trap` e `intr`. |
| `tests/test_trace_compare.py::test_rvfi_file_with_a_bad_line_names_the_line` | Uma linha malformada é nomeada. |
| `tests/test_trace_compare.py::test_cli_reads_the_rvfi_file` | `--hw-format rvfi` na linha de comando. |
| `tests/test_trace_compare.py::test_cli_exit_status` | Os status de saída do comando. |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
