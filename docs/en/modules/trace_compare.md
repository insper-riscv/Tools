# `trace_compare`

Compares, instruction by instruction, what Spike retired with what the design retired, and points at the first divergence. It tells a hardware defect from a software defect: Spike is the reference of the ISA, so the first instruction where the design disagrees with it is where to look.

## 1. Usage

```bash
uv run riscv-tools trace-compare --spike-log spike.log --hw-trace hw.jsonl
uv run riscv-tools trace-compare --spike-log spike.log --hw-trace hw.jsonl \
    --mask-csr time,mcycle --mask-mmio 0x10000000:0x1000 --mask-interrupts
```

Spike writes the log with `-l --log=spike.log --log-commits`; `trace_compare.record_spike` runs an ELF that way, through the same path as [spike_run](spike_run.md). `--hart N` selects the hart whose lines are read from the Spike log (default `0`).

| Status | Meaning |
| :--- | :--- |
| `0` | The traces agree. |
| `1` | They diverge; the report describes it. |
| `2` | A file is missing or malformed, or a mask is invalid. |

`--format json` replaces the text report with an object with `agree`, `matched`, `masked`, `hw_extra` and, on a divergence, `divergence` (index, field, note and the two records).

## 2. Trace format of the design

JSON Lines, one object per retired instruction, in retirement order. Numbers are integers or `"0x..."` strings; what is absent means "none". A line with `event` and neither `pc` nor `insn`, such as the context and trap lines of `trace decode`, retires no instruction and is skipped.

| Field | Meaning |
| :--- | :--- |
| `pc`, `insn` | Address and encoding (required; a compressed instruction keeps its 16 bits). |
| `rd`, `rd_value` | Destination register and the value written; `rd` 0 or absent means no write. |
| `mem` | `{"op": "r" or "w", "addr": byte, "size": 1, 2, 4 or 8, "value": on a write only}`; `op` is required. |
| `event` | `"trap"` on an instruction that trapped (Spike logs none, so the comparison skips and counts it); `"intr"` on the first instruction of an interrupt handler. |

`--hw-format rvfi` reads the file the Core testbench writes (see `docs/pt-br/pipeline/TRACE.md` in the Core repository): one line by cycle that retires or traps, 21 columns separated by a space, in lower-case hexadecimal without `0x`, in the order `order valid insn trap halt intr mode ixl rs1_addr rs2_addr rs1_rdata rs2_rdata rd_addr rd_wdata pc_rdata pc_wdata mem_addr mem_rmask mem_wmask mem_rdata mem_wdata`. The conversion to the records above is:

| RVFI | Record |
| :--- | :--- |
| `pc_rdata`, `insn` | `pc`, `insn`. |
| `rd_addr`, `rd_wdata` | `rd`, `rd_value`; `rd_addr` 0 means no write. |
| `mem_wmask` or `mem_rmask` not zero | `mem`: the size is the number of bits of the mask, the value is `mem_wdata` shifted down to the lowest bit of the mask, on a write only. |
| `trap` with no `valid` | `event` `"trap"`. |
| `intr` | `event` `"intr"`. |

## 3. What is compared

At each instruction, in order: `pc`, `insn`, `rd`, `rd_value` and the memory access (kind, size, address and, on a write, the value). The report names the first field that differs. A design trace shorter than Spike's is a `length` divergence, unless the rest of Spike's is only the `tohost` wait loop. Extra design instructions after Spike's end are counted and fail only with `--strict-length`. The wait loop is not counted as matched instructions, and a record left out after the end is not an extra instruction. When Spike logs several accesses for one instruction (AMO, `cm.push`, `cm.pop`, misaligned access), the one of the design must be one of the stores or, without a store, one of the loads.

## 4. Limits, masked by explicit option

Some values differ without being a defect. The person asks for each mask and the report says how many values it left out.

| Option | What is no longer compared |
| :--- | :--- |
| `--mask-csr NAMES` | The value read from CSRs (`time`, `cycle`, `instret`, `mcycle`, `minstret`, `mip`, or a number), such as the timer and the counters. |
| `--mask-mmio BASE:SIZE` | The value of loads in a peripheral range that Spike lacks. Spike has to get the range as memory (`-m`), or it traps on the access. |
| `--mask-interrupts` | The records of the handler of each asynchronous interrupt, from the one marked `intr` to the `mret`. |

A masked value taints the registers that depend on it: the address and value of accesses and the `rd_value` computed from it aren't compared either and go into the `derived` count. If a branch reads a masked value and the next `pc` diverges, the report says so in its note. For compressed instructions the registers read aren't decoded, so, while a masked value exists, all value comparisons are skipped (a known limit, never a false defect).

`mtime` and `mtimecmp` are read by loads: mask the CLINT range with `--mask-mmio`. Synchronous traps (ecall, exceptions) happen on both sides and are compared.

## 5. Tests

| Test | What it checks |
| :--- | :--- |
| `tests/test_trace_compare.py::test_spike_log_reads_registers_memory_and_sizes` | The Spike log reader: pc, encoding, register, access and size. |
| `tests/test_trace_compare.py::test_first_divergence_names_the_field` | The first field that differs is named. |
| `tests/test_trace_compare.py::test_store_value_and_load_address_are_compared` | Store value and load address. |
| `tests/test_trace_compare.py::test_a_design_that_stops_early_is_a_length_divergence` | A short design trace. |
| `tests/test_trace_compare.py::test_extra_records_fail_only_in_strict_length` | Extra instructions after Spike's end. |
| `tests/test_trace_compare.py::test_masked_csr_read_and_what_depends_on_it` | The CSR mask and the taint. |
| `tests/test_trace_compare.py::test_branch_on_a_masked_value_explains_the_pc_divergence` | The note on a branch over a masked value. |
| `tests/test_trace_compare.py::test_masked_mmio_load_is_counted` | The peripheral mask. |
| `tests/test_trace_compare.py::test_interrupt_handler_is_skipped_up_to_mret` | The interrupt mask. |
| `tests/test_trace_compare.py::test_trapped_instruction_of_the_design_is_skipped` | The design's `trap` record, which Spike lacks, is skipped and counted. |
| `tests/test_trace_compare.py::test_rvfi_file_gives_register_access_and_events` | The RVFI reader: register, size and value from the mask, `trap` and `intr`. |
| `tests/test_trace_compare.py::test_rvfi_file_with_a_bad_line_names_the_line` | A malformed line is named. |
| `tests/test_trace_compare.py::test_cli_reads_the_rvfi_file` | `--hw-format rvfi` on the command line. |
| `tests/test_trace_compare.py::test_cli_exit_status` | The exit statuses of the command. |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).
