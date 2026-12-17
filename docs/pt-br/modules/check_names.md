# check_names

🌐 [Português](check_names.md) · [English](../../en/modules/check_names.md)

Recusa os nomes que a configuração e o RTL não aceitam. O comando `riscv-tools check-names` lê os arquivos versionados de um repositório e termina com erro quando um deles os escreve.

## 1. O que é recusado

| Recusado | O que escrever |
| :--- | :--- |
| Constantes `HAS_*`, `IS_64` e `IS_E` | `ISA_*`, `PRIV_*`, `MEM_*`, `CAP_COUNTERS`, `RV64` e `RVE` |
| Macros `RV32_HAS_<EXTENSÃO>` e `RV32_IS_E` | `RV_ISA_*`, `RV_PRIV_*` e `RV_RVE` |
| Generics `has_*` que ligam um recurso | `isa_*`, `priv_*`, `mem_*`, `soc_*`, `dbg_trace` e `opt_*` |
| `FLASH_*` e `RAM_*` que descrevem uma região, e as portas do núcleo com `flash`, `rom` ou `ram` | `INSTR_*`, `DATA_*`, `i_imem_*`, `o_imem_*`, `i_dmem_*` e `o_dmem_*` |
| Chaves, regiões e opções `rom` e `ram`, e a seção `flash:` das bancas | `instr`, `data`, `INSTR`, `DATA` e `instr_banks:` |
| Generics `icache_size_bits`, `dcache_*`, `fast_icache_select`, `bypass_page` e `flash_irq_id`, e as constantes `ICACHE_SIZE_BITS` e `DCACHE_SIZE_BITS` | `mem_l1i_size_bits`, `mem_l1d_*`, `fast_mem_l1i_select`, `mem_l1d_bypass_page`, `flash_ctrl_irq_id`, `MEM_L1I_SIZE_BITS` e `MEM_L1D_SIZE_BITS` |
| A chave `default_timeout_s` e as bases `config/internal.yaml` e `config/sdram.yaml` | `default_timeout_seconds`, `config/onchip.yaml` e `config/data-sdram.yaml` |
| Comandos `write-rom`, `zero-ram`, `dump-ram`, `load-ram` e `load-flash` | `write-instr`, `zero-data`, `dump-data`, `load-data` e `load-instr` |

O que é tecnologia fica: um controlador ou um chip de FLASH, a SDRAM, a SRAM, os blocos de memória de um FPGA, o campo `type` de uma memória, os símbolos `__flash` e `__ram` do picolibc e as macros `RV32_HAS_DISPLAY` e `RV32_HAS_TIMER`.

A leitura de um `platform.yaml` ou de um `config.yaml` e a opção `--set` aplicam as mesmas regras e param no primeiro arquivo que as quebra.

## 2. Arquivos deixados de fora

`.github/`, pastas `vendor/`, arquivos de trava e binários não são lidos, e os submódulos se conferem no próprio repositório. Um arquivo que precisa escrever um nome recusado entra no `paths.yaml`:

```yaml
tree:
  check_names:
    exclude: [docs/historico/*]
```

## 3. Testes

| Teste | O que confere |
| :--- | :--- |
| `tests/test_check_names.py` | Os nomes recusados, o que é tecnologia, os arquivos deixados de fora e a recusa na leitura |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
