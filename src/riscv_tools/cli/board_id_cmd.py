"""Os subcomandos `board scan`, `select`, `lock` e `doctor`."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from riscv_tools import run_overrides
from riscv_tools.board import (
    BoardBusyError,
    BoardError,
    BoardLock,
    CableReport,
    scan,
)
from riscv_tools.board.doctor import FAIL, Check, missing_tool, run_doctor
from riscv_tools.board.inventory import USER_FILE, dump_inventory
from riscv_tools.board.register import MOVED, register
from riscv_tools.board.runtime import (
    boards_directories,
    build_environment,
    override_request,
    platform_choice,
)
from riscv_tools.board.select import (
    Environment,
    Request,
    Selection,
    present,
    select_board,
)
from riscv_tools.board.usb import list_cable_users, read_usb
from riscv_tools.board.usb_only import UsbOnly, usb_only
from riscv_tools.cli.common import project_root
from riscv_tools.process import NO_LIMIT, run_tool


def _environment(args: argparse.Namespace) -> Environment:
    """Lê o host como as opções dizem."""
    directories = boards_directories(args.boards_dir, project_root(args))
    inventory = Path(args.inventory) if args.inventory else None
    try:
        return build_environment(directories, inventory, args.host)
    except BoardError as error:
        _fail(error)
        raise


def _request(args: argparse.Namespace) -> Request:
    """Monta o pedido de escolha a partir das opções.

    Cada escolha que o subcomando deixa em aberto vem da opção global ou
    da variável de ambiente dela.
    """
    override = override_request(run_overrides.current())
    platform = Path(args.platform) if args.platform else None
    board, allowed = platform_choice(platform)
    return Request(
        cable=args.cable or override.cable,
        board_id=args.board_id or override.board_id,
        board=args.board or override.board,
        platform_board=board,
        allowed=allowed,
        free=args.free,
    )


def _print_selection(selection: Selection, as_json: bool) -> None:
    """Imprime uma escolha."""
    data = selection.as_dict()
    if as_json:
        print(json.dumps(data, indent=2))
        return
    for key, value in data.items():
        if key != "warnings":
            print(f"{key}: {value}")
    for warning in selection.warnings:
        print(f"warning: {warning}", file=sys.stderr)


def _fail(error: BoardError) -> None:
    """Relata um erro de placa e sai."""
    prefix = f"case {error.case}: " if error.case else ""
    print(f"error: {prefix}{error}", file=sys.stderr)
    sys.exit(3 if isinstance(error, BoardBusyError) else 2)


def _scan_json(reports: list[CableReport], only: list[UsbOnly]) -> str:
    """Escreve a varredura em JSON, com as placas só de USB no fim."""
    return json.dumps(
        [
            {
                "cable": r.cable.name,
                "port": r.port,
                "chain": [d.idcode for d in r.cable.devices],
                "boards": list(r.boards),
                "inventory_id": r.entry.id if r.entry else None,
                "problem": r.problem,
            }
            for r in reports
        ]
        + [
            {
                "cable": None,
                "usb_id": o.usb_id,
                "boards": [o.board],
                "problem": f"on the USB without a chain: {o.state}",
            }
            for o in only
        ],
        indent=2,
    )


def _print_scan(reports: list[CableReport], only: list[UsbOnly]) -> None:
    """Imprime a varredura, os cabos e depois as placas só de USB."""
    for report in reports:
        chain = " ".join(d.idcode for d in report.cable.devices) or "-"
        known = ", ".join(report.boards) or "unknown"
        entry = report.entry.id if report.entry else "-"
        print(f"{report.cable.name}  port={report.port}  chain={chain}")
        print(f"  board: {known}  inventory: {entry}")
        if report.problem:
            print(f"  problem: {report.problem}")
    for item in only:
        print(f"usb {item.usb_id}  board: {item.board}")
        print(f"  no chain yet: {item.state}")


def _save_inventory(
    args: argparse.Namespace, env: Environment, reports: list[CableReport]
) -> None:
    """Registra os cabos certos no arquivo de inventário."""
    assign = dict(a.split("=", 1) for a in args.assign)
    saved, notes = register(env.inventory, reports, assign)
    default = USER_FILE.expanduser()
    target = Path(args.inventory) if args.inventory else default
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(dump_inventory(saved), encoding="utf-8")
    print(f"inventory saved: {target}")
    for note in notes:
        if note.startswith(MOVED):
            print(note)
        else:
            print(f"not saved: {note}", file=sys.stderr)


def cmd_board_scan(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools board scan`.

    Lista cada cabo com a cadeia, a porta USB, as placas que pode ser e
    a entrada de inventário da porta. Com --save, registra no inventário
    do host os cabos certos.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos, com boards_dir, inventory, host, save, assign
        e json.
    """
    env = _environment(args)
    reports = scan(env.cables, env.boards, env.inventory, env.resolve_port)
    only = usb_only(env.boards, read_usb(), reports)
    if args.json:
        print(_scan_json(reports, only))
    else:
        _print_scan(reports, only)
    if args.save:
        _save_inventory(args, env, reports)


def cmd_board_select(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools board select`.

    Escolhe a placa e o cabo pela precedência --cable, --board-id,
    --board, o `board:` da plataforma e auto. Com --all, lista todas as
    placas presentes do pedido.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos, com as opções de escolha, json e all.
    """
    env = _environment(args)
    request = _request(args)
    try:
        if args.all:
            name = request.board or request.platform_board
            wanted = {name} if name and name != "auto" else None
            found = present(env, wanted)
            print(json.dumps([s.as_dict() for s in found], indent=2))
            return
        _print_selection(select_board(env, request), args.json)
    except BoardError as error:
        _fail(error)


def _hold(selection: Selection) -> int:
    """Imprime a escolha e mantém a trava até o stdin fechar."""
    print(json.dumps(selection.as_dict()), flush=True)
    sys.stdin.read()
    return 0


def _run_command(selection: Selection, command: list[str]) -> int:
    """Roda o comando de uma trava, avisando que placa ele segura."""
    env = dict(os.environ)
    env["RISCV_TOOLS_CABLE"] = selection.cable
    env["RISCV_TOOLS_BOARD"] = selection.board
    # A pessoa digitou o comando depois de `--`, então o nome dele é o
    # permitido.
    return run_tool(
        command,
        allowed=[Path(command[0]).name],
        env=env,
        check=False,
        timeout=NO_LIMIT,
    ).returncode


def cmd_board_lock(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools board lock`.

    Escolhe a placa, toma a trava dela com o dono registrado e a mantém
    enquanto o comando depois de `--` roda, ou, com --hold, até a
    entrada padrão fechar (um runner a mantém aberta na sessão dele).

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos, com as opções de escolha, wait, hold e
        command.
    """
    env = _environment(args)
    command: list[str] = list(args.lock_command)
    if command[:1] == ["--"]:
        command = command[1:]
    if not command and not args.hold:
        sys.exit("board lock needs a command after `--`, or --hold")
    code = 0
    try:
        selection = select_board(env, _request(args))
        started = time.monotonic()
        with BoardLock(selection.lock_file, args.wait):
            if time.monotonic() - started > 1:
                print(
                    f"waited {time.monotonic() - started:.0f} s",
                    file=sys.stderr,
                )
            code = (
                _hold(selection)
                if args.hold
                else _run_command(selection, command)
            )
    except BoardError as error:
        _fail(error)
    sys.exit(code)


def _doctor_checks(args: argparse.Namespace) -> list[Check]:
    """Roda as checagens ou diz por que não rodam."""
    if shutil.which("jtagconfig") is None:
        return [missing_tool()]
    try:
        env = _environment(args)
    except subprocess.CalledProcessError as error:
        return [Check("jtagconfig", FAIL, f"failed: {error}")]
    return run_doctor(env, read_usb(), list_cable_users())


def cmd_board_doctor(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools board doctor`.

    Roda as checagens de cabo, cadeia, processos e placas especiais e
    imprime o que falta, sem mudar nada. Sai com 1 numa falha.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos, com boards_dir, inventory, host e json.
    """
    checks = _doctor_checks(args)
    if args.json:
        print(json.dumps([c.__dict__ for c in checks], indent=2))
    for check in [] if args.json else checks:
        print(f"[{check.level}] {check.name}: {check.detail}")
        if check.hint:
            print(f"       -> {check.hint}")
    sys.exit(1 if any(c.level == FAIL for c in checks) else 0)
