"""O subcomando `trace`: configura, coleta e decodifica."""

import argparse
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import yaml

from riscv_tools import trace_common as tc
from riscv_tools.process import ToolTimeoutError
from riscv_tools.trace_common.protocols import decoder
from riscv_tools.trace_common.report import as_json, as_text


def _settings(args: argparse.Namespace) -> tc.TraceSettings:
    """Lê o trace da plataforma, com o protocolo pedido."""
    settings = tc.TraceSettings()
    if args.platform:
        settings = tc.load_settings(Path(args.platform))
    if args.protocol:
        settings = settings._replace(protocol=args.protocol)
    return settings


def _options(pairs: list[str]) -> dict[str, str]:
    """Separa as opções `CHAVE=VALOR`."""
    options: dict[str, str] = {}
    for pair in pairs:
        key, separator, value = pair.partition("=")
        if not separator:
            raise ValueError(f"--option wants KEY=VALUE, not {pair!r}")
        options[key] = value
    return options


def _write(rows: list[str]) -> None:
    """Escreve a saída; quem lê pode fechar o pipe antes do fim."""
    try:
        sys.stdout.write("".join(f"{row}\n" for row in rows))
        sys.stdout.flush()
    except BrokenPipeError:
        # O interpretador ainda descarrega a saída ao sair.
        sink = os.open(os.devnull, os.O_WRONLY)
        os.dup2(sink, sys.stdout.fileno())


def _decode(args: argparse.Namespace) -> None:
    """Reconstrói a execução de um arquivo de trace."""
    settings = _settings(args)
    program = tc.load_program(Path(args.elf))
    data = Path(args.input).read_bytes()
    decode = decoder(settings.protocol)
    options = _options(args.option)
    events = list(decode(data, program, settings, options))
    addresses = [e.pc for e in events if isinstance(e, tc.Retired)]
    locations = tc.locate(Path(args.elf), addresses, args.addr2line)
    if args.format == "json":
        rows = as_json(events, locations, program)
    else:
        rows = as_text(events, locations)
    _write(rows)


def _target(args: argparse.Namespace) -> None:
    """Fala com os componentes de trace do alvo."""
    bus = tc.OpenOcdBus(args.host, args.port)
    try:
        funnel = getattr(args, "funnel_base", None)
        control = tc.TraceControl(bus, args.te_base, args.sink_base, funnel)
        if args.trace_command == "configure":
            control.configure(_settings(args), _options(args.option))
        elif args.trace_command == "start":
            control.start(args.stop_on_wrap)
        elif args.trace_command == "stop":
            control.stop()
        else:
            data, wrapped = control.collect()
            Path(args.output).write_bytes(data)
            note = ""
            if wrapped:
                note = (
                    ", wrapped: the oldest packets were lost; decode "
                    "with --option wrapped=true"
                )
            print(f"trace: {len(data)} bytes in {args.output}{note}")
    finally:
        bus.close()


def cmd_trace(args: argparse.Namespace) -> None:
    """Executa o `riscv-tools trace`.

    Não lê `args.config`.

    Parameters
    ----------
    args : argparse.Namespace
        `trace_command` e os argumentos desse comando.

    Returns
    -------
    None
        Encerra com status 2 num arquivo, parâmetro ou alvo inválido.
    """
    run: Callable[[argparse.Namespace], None] = _target
    if args.trace_command == "decode":
        run = _decode
    try:
        run(args)
    except (
        OSError,
        ValueError,
        subprocess.SubprocessError,
        ToolTimeoutError,
        yaml.YAMLError,
    ) as error:
        print(f"trace: {error}", file=sys.stderr)
        sys.exit(2)
