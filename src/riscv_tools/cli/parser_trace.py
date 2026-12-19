"""Registra o grupo de comandos `trace`."""

from typing import Any

from riscv_tools.cli.parser_util import add_command, add_group
from riscv_tools.cli.trace_session_cmd import cmd_trace
from riscv_tools.trace_common.lines import ADDR2LINE
from riscv_tools.trace_common.settings import FORMATS

_LAST_PORT = 65535
_TARGET_COMMANDS = (
    ("configure", "Wake the trace components and write the platform modes"),
    ("start", "Enable the sink, the encoder and the instruction trace"),
    ("stop", "Disable the trace and wait for what is in flight"),
    ("collect", "Read the trace recorded in the RAM sink into a file"),
)


def _address(text: str) -> int:
    """Lê um endereço em decimal ou com prefixo de base."""
    value = int(text, 0)
    if value < 0:
        raise ValueError(f"{text} is a negative address")
    return value


def _port(text: str) -> int:
    """Lê uma porta TCP, de 1 a 65535."""
    value = int(text)
    if not 1 <= value <= _LAST_PORT:
        raise ValueError(f"{text} is out of 1 to {_LAST_PORT}")
    return value


def _add_platform(parser: Any) -> None:
    """Acrescenta os argumentos que dizem que trace o hardware tem."""
    parser.add_argument("--platform", help="platform.yaml of the hardware")
    parser.add_argument(
        "--protocol",
        choices=FORMATS,
        help="Overrides DBG_TRACE_FORMAT of the platform",
    )


def _add_options(parser: Any, help_text: str) -> None:
    """Acrescenta o `--option KEY=VALUE`, que pode repetir."""
    parser.add_argument(
        "--option",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help=help_text,
    )


def add_trace_commands(sub: Any) -> None:
    """Registra `trace configure|start|stop|collect|decode`.

    Parameters
    ----------
    sub : Any
        Os subanalisadores do analisador principal.
    """
    group = add_group(sub, "trace", "Configure, collect and decode the trace")
    for name, text in _TARGET_COMMANDS:
        p = add_command(group, cmd_trace, name, description=text)
        p.add_argument("--te-base", type=_address, required=True)
        p.add_argument("--sink-base", type=_address, required=True)
        p.add_argument("--host", default="localhost")
        p.add_argument("--port", type=_port, default=6666)
        if name in ("configure", "stop"):
            p.add_argument("--funnel-base", type=_address)
        if name == "configure":
            _add_platform(p)
            _add_options(p, "Protocol mode or optimization, repeatable")
        if name == "start":
            p.add_argument("--stop-on-wrap", action="store_true")
        if name == "collect":
            p.add_argument("--output", required=True)
    p = add_command(
        group,
        cmd_trace,
        "decode",
        description="Rebuild the execution from a trace file",
    )
    _add_platform(p)
    p.add_argument("--elf", required=True, help="Program built with -g")
    p.add_argument("--input", required=True, help="Recorded trace bytes")
    p.add_argument("--format", choices=("text", "json"), default="text")
    p.add_argument("--addr2line", default=ADDR2LINE)
    _add_options(p, "Option of the protocol decoder, repeatable")
