"""The names that are refused and what to write instead.

The switches take a prefix that says what they turn on (`ISA_`, `PRIV_`,
`MEM_`, `CAP_`, `SOC_`, `DBG_`, `OPT_`) and the two memories take the
name of what they hold, instructions and data. `FLASH`, `ROM` and `RAM`
stay where they are about a technology, such as a FLASH controller, an
SDRAM or the `type` of a memory, so every rule looks only for the
contexts that name one of the two memories.
"""

import re
from typing import NamedTuple


class Rule(NamedTuple):
    """One refused spelling.

    Parameters
    ----------
    pattern : re.Pattern of str
        What is refused; the whole match is reported.
    replacement : str
        What to write instead, for the message.
    suffixes : tuple of str
        The file suffixes the rule reads; empty reads every file.
    """

    pattern: re.Pattern[str]
    replacement: str
    suffixes: tuple[str, ...] = ()


_SWITCHES = {
    "M": "ISA_M",
    "ZMMUL": "ISA_ZMMUL",
    "ZICSR": "ISA_ZICSR",
    "ZICNTR": "ISA_ZICNTR",
    "ZIHPM": "ISA_ZIHPM",
    "SSCOFPMF": "ISA_SSCOFPMF",
    "ZIFENCEI": "ISA_ZIFENCEI",
    "ZICCLSM": "ISA_ZICCLSM",
    "ZICOND": "ISA_ZICOND",
    "ZIMOP": "ISA_ZIMOP",
    "ZIHINTNTL": "ISA_ZIHINTNTL",
    "ZIHINTPAUSE": "ISA_ZIHINTPAUSE",
    "INTERRUPTS": "PRIV_M_INTERRUPTS",
    "ACCESS_FAULTS": "PRIV_ACCESS_FAULTS",
}

_CONSTANTS = {f"HAS_{name}": new for name, new in _SWITCHES.items()} | {
    "IS_64": "RV64",
    "IS_E": "RVE",
    "HAS_ICACHE": "MEM_L1I",
    "HAS_DCACHE": "MEM_L1D",
    "HAS_ANY_COUNTER": "CAP_COUNTERS",
    "HAS_MULTIPLICATION": "ISA_ZMMUL",
    "HAS_SSCOF": "ISA_SSCOFPMF",
}

# Os `RV32_HAS_*` dos periféricos (display e temporizador) ficam.
_MACROS = {f"RV32_HAS_{name}": f"RV_{new}" for name, new in _SWITCHES.items()}
_MACROS["RV32_IS_E"] = "RV_RVE"

_GENERICS = {
    f"has_{name.lower()}": new.lower() for name, new in _SWITCHES.items()
} | {
    "has_trace": "dbg_trace",
    "has_e": "rve",
    "has_icache": "mem_l1i",
    "has_dcache": "mem_l1d",
    "has_dcache_bypass": "mem_l1d_bypass",
    "has_uart": "soc_uart",
    "has_uart_jtag": "soc_uart_jtag",
    "has_uart_pins": "soc_uart_pins",
    "has_timer": "soc_timer",
    "has_switches": "soc_switches",
    "has_keys": "soc_keys",
    "has_display": "soc_display",
    "has_flash_ctrl": "soc_flash_ctrl",
    "has_flash_controller": "soc_flash_ctrl",
    "has_peripherals": "soc_peripherals",
    "HAS_PERIPHERALS": "SOC_PERIPHERALS",
    "has_dp": "opt_dp",
    "has_rw": "opt_rw",
    "has_tone": "opt_tone",
    "has_flow_control": "opt_flow_control",
}

# Generics, constantes e chaves com outro nome.
_RENAMED = {
    "icache_size_bits": "mem_l1i_size_bits",
    "dcache_size_bits": "mem_l1d_size_bits",
    "ICACHE_SIZE_BITS": "MEM_L1I_SIZE_BITS",
    "DCACHE_SIZE_BITS": "MEM_L1D_SIZE_BITS",
    "dcache_write_buffer": "mem_l1d_write_buffer",
    "dcache_scratch_kib": "mem_l1d_scratch_kib",
    "dcache_scratch_base_kib": "mem_l1d_scratch_base_kib",
    "dcache_hit_latency": "mem_l1d_hit_latency",
    "fast_icache_select": "fast_mem_l1i_select",
    "bypass_page": "mem_l1d_bypass_page",
    "flash_irq_id": "flash_ctrl_irq_id",
    "default_timeout_s": "default_timeout_seconds",
}

_MEMORY = {"rom": "instr", "ram": "data"}
_REGIONS = {"FLASH": "INSTR", "RAM": "DATA"}

# Chaves de configuração e generics das memórias, depois de `rom_` ou
# `ram_`.
_ROM_KEYS = (
    "base words origin first_end emulated mem_instances mem_names mif_target"
    " write_method file external addr_width size_bytes end_kib bytes hex"
    " storage_origin_kib"
)
_RAM_KEYS = (
    "base words segments storage mem_instance mem_name backend tests"
    " target_config extensions file external addr_width size_bytes base_kib"
    " end_kib chip_offset bytes limit hex_path"
)
_KEYS = {
    f"{old}_{stem}": f"{_MEMORY[old]}_{stem}"
    for old, stems in (("rom", _ROM_KEYS), ("ram", _RAM_KEYS))
    for stem in stems.split()
}

_COMMANDS = {
    "write-rom": "write-instr",
    "zero-ram": "zero-data",
    "dump-ram": "dump-data",
    "load-ram": "load-data",
    "load-flash": "load-instr",
}

_YAML = (".yaml", ".yml")
_BEFORE = r"(?<![A-Za-z0-9_])"
_AFTER = r"(?![A-Za-z0-9_])"


def _words(
    table: dict[str, str], after: str = _AFTER, flags: int = 0
) -> list[Rule]:
    """Build one rule for each word of a table."""
    return [
        Rule(re.compile(_BEFORE + re.escape(old) + after, flags), new)
        for old, new in table.items()
    ]


def _build() -> tuple[Rule, ...]:
    """Build every rule."""
    rules = _words(_CONSTANTS) + _words(_MACROS)
    # Uma chamada de função com o mesmo nome não é um generic.
    rules += _words(_GENERICS, _AFTER + r"(?!\()")
    rules += _words(_KEYS, _AFTER + r"(?!\()")
    rules += _words(_RENAMED, _AFTER + r"(?!\()")
    rules += [
        Rule(re.compile(r"config/internal\.yaml"), "config/onchip.yaml"),
        Rule(re.compile(r"config/sdram\.yaml"), "config/data-sdram.yaml"),
    ]
    rules += _words({k.upper(): v.upper() for k, v in _KEYS.items()})
    rules += [
        Rule(
            re.compile(
                _BEFORE + r"(?:RV32_)?(?:FLASH|RAM)\d*_(?:BASE_KIB|END_KIB|"
                r"BASE|END|ON_BUS|STORAGE_BYTES|LAST_PAGE|CHIP_OFFSET|"
                r"CHIP_LOW_BITS|CHIP_ALIGNED|CHIP_HIGH|WINDOW_KIB)" + _AFTER
            ),
            "INSTR_ or DATA_ (RV_INSTR_ or RV_DATA_ in a macro)",
        ),
        # Portas do núcleo; as do chip de FLASH (cmd, buf) e as de um
        # bloco de memória de um periférico ficam.
        Rule(
            re.compile(
                r"(?<![A-Za-z0-9])[io]_(?:flash|rom)_(?:addr2?|rden2?|data2?|"
                r"line|advance|rdata_x|rdata)" + _AFTER
            ),
            "i_imem_ or o_imem_",
        ),
        Rule(
            re.compile(
                r"(?<![A-Za-z0-9])(?:o_ram_(?:wdata|rden|wren|en|byteena)|"
                r"i_ram_rdata|[io]_ram[id]_\w+)" + _AFTER
            ),
            "i_dmem_ or o_dmem_",
        ),
        Rule(
            re.compile(r"(?<![\w-])--(?:rom|ram)(?![\w-])"), "--instr, --data"
        ),
        Rule(
            re.compile(_BEFORE + r"(?:rom|ram)=(?=int|ext)"),
            "instr= or data=",
        ),
        Rule(
            re.compile(r"(?:^\s*(?:- )?|[{,]\s*)(?:rom|ram):(?=\s+[A-Z])"),
            "instr: or data:",
            _YAML,
        ),
        Rule(re.compile(r"(?:^\s*|[{,]\s*)ram_limit:"), "data_limit:", _YAML),
        Rule(
            re.compile(
                r"\b(?:region|instr|data|rom|ram):\s+(?:FLASH|RAM)\b"
                r"|\bexpect:\s+(?:FLASH|RAM)\."
            ),
            "the region INSTR or DATA",
            _YAML,
        ),
        Rule(re.compile(r"^flash:\s*$"), "instr_banks:", _YAML),
    ]
    rules += [
        Rule(re.compile(rf"(?<![\w-]){old}(?![\w-])"), new)
        for old, new in _COMMANDS.items()
    ]
    return tuple(rules)


RULES = _build()
