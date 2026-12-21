"""Registra os subcomandos que só leem arquivos ou rodam ferramentas."""

from typing import Any

from riscv_tools.cli.boot_size_cmd import cmd_check_boot_size
from riscv_tools.cli.config_pkg_cmd import cmd_generate_config_pkg
from riscv_tools.cli.flash_image_cmd import cmd_flash_image
from riscv_tools.cli.guides_cmd import cmd_check_guides
from riscv_tools.cli.parser_util import add_command
from riscv_tools.cli.sources_cmd import cmd_sources
from riscv_tools.cli.tools_cmd import (
    cmd_check_memory_map,
    cmd_check_paths,
    cmd_generate_memory_map,
    cmd_profiles,
    cmd_timing_paths,
    cmd_vhdl_sort,
)
from riscv_tools.cli.trace_cmd import cmd_trace_compare
from riscv_tools.cli.tree_cmd import cmd_check_names, cmd_check_tree
from riscv_tools.cli.vhdl_style_cmd import (
    cmd_check_vhdl_style,
    cmd_vhdl_files,
    cmd_vsg_config,
    cmd_vsg_rules,
)
from riscv_tools.sources import VARIANTS
from riscv_tools.tree_check import KINDS

_DEFAULT_NPATHS = 30


def _add_check_boot_size(sub: Any) -> None:
    """Registra `check-boot-size`.

    Parameters
    ----------
    sub : Any
        Os subparsers do leitor principal.
    """
    p = add_command(
        sub,
        cmd_check_boot_size,
        "check-boot-size",
        description=(
            "Assemble the boot memory of a platform with the toolchain and "
            "fail when it does not fit the BOOT_MEMORY"
        ),
    )
    p.add_argument(
        "--platform",
        required=True,
        help="Platform YAML (relative to --root) with generate.boot_ld",
    )
    p.add_argument(
        "--gcc",
        default="riscv32-unknown-elf-gcc",
        help="Compiler of the toolchain",
    )
    p.add_argument(
        "--objdump",
        default="riscv32-unknown-elf-objdump",
        help="objdump of the toolchain",
    )
    p.add_argument(
        "--build-dir",
        help="Where to write the measure build (default: a temporary folder)",
    )


def _add_trace_compare(sub: Any) -> None:
    """Registra `trace-compare`.

    Parameters
    ----------
    sub : Any
        Os subparsers do leitor principal.
    """
    p = add_command(
        sub,
        cmd_trace_compare,
        "trace-compare",
        description="Compare the instructions Spike retired with the ones "
        "the design retired and report the first divergence",
    )
    p.add_argument("--spike-log", required=True, help="Spike -l --log-commits")
    p.add_argument(
        "--hw-trace", required=True, help="Retirement trace (JSON Lines)"
    )
    p.add_argument(
        "--hw-format",
        choices=["jsonl", "rvfi"],
        default="jsonl",
        help="Layout of --hw-trace: the JSON Lines of the project or the "
        "file of the Core testbench (RVFI)",
    )
    p.add_argument("--hart", type=int, default=0, help="Hart of the Spike log")
    p.add_argument(
        "--mask-csr",
        default=None,
        metavar="NAME[,NAME...]",
        help="CSRs (name or number) whose reads aren't compared, such as "
        "time,mcycle",
    )
    p.add_argument(
        "--mask-mmio",
        action="append",
        default=[],
        metavar="BASE:SIZE",
        help="Range whose loads aren't compared (peripherals Spike lacks; "
        "map it to Spike as memory), repeatable",
    )
    p.add_argument(
        "--mask-interrupts",
        action="store_true",
        help="Skip each interrupt handler of the design (from the record "
        "marked intr to its mret)",
    )
    p.add_argument(
        "--strict-length",
        action="store_true",
        help="Fail when the design retires more than Spike",
    )
    p.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
        help="Report for a person or for the CI",
    )


def add_tool_commands(sub: Any) -> None:
    """Registra os subcomandos que só leem arquivos ou ferramentas.

    Parameters
    ----------
    sub : Any
        Os subparsers do leitor principal.
    """
    p = add_command(
        sub,
        cmd_profiles,
        "profiles",
        description="List every valid core profile of a profile specification",
    )
    p.add_argument(
        "--spec",
        required=True,
        help="YAML with the extensions and their rules",
    )
    p.add_argument(
        "--format",
        choices=["names", "json", "generics"],
        default="names",
        help="names: one per line; generics: name and GHDL -g flags; json: "
        "all",
    )
    p.add_argument(
        "--sample",
        type=int,
        help="print at most this many profiles, checked by the rules "
        "without listing them all; always the same ones",
    )

    p = add_command(
        sub,
        cmd_vhdl_sort,
        "vhdl-sort",
        description=(
            "Print VHDL files in GHDL analyze order (dependencies first)"
        ),
    )
    p.add_argument("files", nargs="+", help="VHDL source files to order")

    p = add_command(
        sub,
        cmd_check_memory_map,
        "check-memory-map",
        description=(
            "Check every hand-written copy of the memory map against the "
            "platform YAML"
        ),
    )
    p.add_argument(
        "--platform",
        required=True,
        help="Platform YAML (relative to --root): the map and the checks",
    )
    p.add_argument(
        "--accept-inferred-pins",
        action="store_true",
        help="Allow a board pin that is only inferred (rule V16)",
    )
    p.add_argument(
        "--require-optional-checks",
        action="store_true",
        help="Fail an `optional` check whose file is absent instead of "
        "skipping it, for the repository that holds those files",
    )

    _add_check_boot_size(sub)
    _add_generation_commands(sub)
    _add_style_commands(sub)


def _add_generation_commands(sub: Any) -> None:
    """Registra os comandos que geram arquivos do mapa de memória.

    Parameters
    ----------
    sub : Any
        Os subparsers do leitor principal.
    """
    p = add_command(
        sub,
        cmd_generate_memory_map,
        "generate-memory-map",
        description=(
            "Write the linker flags, the boot memory linker script and the "
            "VHDL package of the map from the platform YAML"
        ),
    )
    p.add_argument(
        "--platform",
        required=True,
        help="Platform YAML (relative to --root): the map and `generate`",
    )
    p.add_argument(
        "--check",
        action="store_true",
        help="Only compare the generated files with what is on disk",
    )

    p = add_command(
        sub,
        cmd_generate_config_pkg,
        "generate-config-pkg",
        description=(
            "Write the config_pkg (the VHDL package of constants) of a "
            "platform or of a variant of it"
        ),
    )
    p.add_argument(
        "--platform",
        required=True,
        help="Platform YAML (relative to --root)",
    )
    p.add_argument(
        "--set",
        action="append",
        metavar="NAME=VALUE",
        help="Variant: RV64, RVE and the ISA_, PRIV_ and MEM_ constants "
        "take true or false and ADDR_BITS an integer (repeatable)",
    )
    p.add_argument(
        "--output",
        help="File to write (relative to --root); default: standard output",
    )

    p = add_command(
        sub,
        cmd_check_paths,
        "check-paths",
        description=(
            "Fail when a file path listed in the project's configuration does"
            " not exist"
        ),
    )
    p.add_argument(
        "--manifest",
        required=True,
        help="Manifest YAML (relative to --root) listing the references to "
        "check",
    )

    _add_tree_commands(sub)

    p = add_command(
        sub,
        cmd_sources,
        "sources",
        description=(
            "Print the source files of a target in analysis order, read "
            "from the `provides` manifests of the repository and of the "
            "ones mounted below it"
        ),
    )
    p.add_argument(
        "target",
        nargs="+",
        help="Component to build, as <repository>/<component>; a bare "
        "name is a component of the repository at --root",
    )
    p.add_argument(
        "--variant",
        choices=list(VARIANTS),
        help="Swap the components the variant replaces (asic: memories "
        "and pins made of macros)",
    )


def _add_style_commands(sub: Any) -> None:
    """Registra as conferências de estilo e a troca de componentes.

    Parameters
    ----------
    sub : Any
        Os subparsers do leitor principal.
    """
    p = add_command(
        sub,
        cmd_check_vhdl_style,
        "check-vhdl-style",
        description=(
            "Shortcut for the VSG: fail when a VHDL file breaks the style "
            "guide of the project (vendor code and Quartus IPs are left out)"
        ),
    )
    p.add_argument(
        "--full",
        action="store_true",
        help="Apply every rule of vsg.yaml (default: the rules the CI "
        "gate demands)",
    )

    _add_trace_compare(sub)

    p = add_command(
        sub,
        cmd_check_guides,
        "check-guides",
        description="Check the repository against the contribution guides "
        "of the organization (Python, VHDL, C and C++, Rust, Bash, "
        "Dockerfile, Markdown, Dart)",
    )
    p.add_argument(
        "--lang",
        default=None,
        help="Languages to check, separated by commas (default: the ones "
        "the repository has)",
    )
    p.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
        help="Report for a person or for the CI",
    )
    p.add_argument(
        "--fix",
        action="store_true",
        help="Apply the formatters, then check again",
    )
    p.add_argument(
        "--list",
        action="store_true",
        help="List the languages found and the tools of each, and the "
        "ones the image lacks, without running any",
    )

    p = add_command(
        sub,
        cmd_vsg_config,
        "vsg-config",
        description="Print the path of the VSG configuration of the project",
    )
    p.add_argument(
        "--board",
        action="store_true",
        help="Print the layer for the top-levels of the board instead",
    )

    add_command(
        sub,
        cmd_vsg_rules,
        "vsg-rules",
        description="Print the path of the local VSG rules of the project",
    )

    p = add_command(
        sub,
        cmd_vhdl_files,
        "vhdl-files",
        description="List the VHDL files the style guide covers",
    )
    p.add_argument(
        "--board",
        action="store_true",
        help="List the top-levels of the board (folders of a device "
        "family) instead of "
        "the other files",
    )

    p = add_command(
        sub,
        cmd_flash_image,
        "flash-image",
        description="Pack a program into the image of a bank of the "
        "instruction memory, check an image or send it over the JTAG UART "
        "or the SDRAM debug port",
    )
    p.add_argument(
        "action",
        choices=["pack", "verify", "send"],
        help="pack: header and payload into an image; verify: check an "
        "image; send: give an image to the program that updates the "
        "instruction memory "
        "(needs --config)",
    )
    p.add_argument(
        "input",
        help="pack: the program (.bin); verify and send: the image",
    )
    p.add_argument("--output", help="pack: the image to write")
    p.add_argument(
        "--version",
        type=int,
        default=0,
        help="pack: version of the image (default 0)",
    )
    p.add_argument(
        "--platform",
        help="pack: platform YAML (relative to --root) with the bank",
    )
    p.add_argument(
        "--via",
        choices=["uart", "debug"],
        default="uart",
        help="send: uart gives the image to the program that updates the "
        "instruction memory; debug writes it into its bank in the SDRAM "
        "through the debug port, with the core held (needs --bank and "
        "--platform or "
        "memory.sdram_windows)",
    )
    p.add_argument(
        "--bank",
        help="pack: name of the bank of the platform the image must fit",
    )

    p = add_command(
        sub,
        cmd_timing_paths,
        "timing-paths",
        description="List the worst setup paths of every clock domain of the "
        "compiled "
        "Quartus project, grouped by register",
    )
    p.add_argument(
        "--npaths",
        type=int,
        default=_DEFAULT_NPATHS,
        help=(
            "Setup paths to ask for in each clock domain "
            f"(default: {_DEFAULT_NPATHS})"
        ),
    )
    p.add_argument(
        "--model",
        choices=["slow", "fast"],
        default="slow",
        help="Timing model (default: slow, 1100 mV and 85 C)",
    )
    p.add_argument("--out", help="Also write the table to this file")


def _add_tree_commands(sub: Any) -> None:
    """Registra as conferências dos arquivos de um repositório.

    Parameters
    ----------
    sub : Any
        Os subparsers do leitor principal.
    """
    p = add_command(
        sub,
        cmd_check_tree,
        "check-tree",
        description=(
            "Fail when the tree of a repository breaks the layout every "
            "repository shares"
        ),
    )
    p.add_argument(
        "--kind",
        required=True,
        choices=KINDS,
        help="Kind of repository, which decides the rules that apply",
    )
    p.add_argument(
        "--only",
        help="Comma-separated rules to run (default: every rule of the "
        "kind); a repository that has not finished its reorganization "
        "names the rules it already meets",
    )

    add_command(
        sub,
        cmd_check_names,
        "check-names",
        description=(
            "Fail when a tracked file writes an earlier name of a switch or "
            "of the instruction and data memories"
        ),
    )
