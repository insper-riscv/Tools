"""Os comandos da interface JSON do app."""

import argparse
import sys
from functools import partial
from pathlib import Path
from typing import Any, cast

from riscv_tools.app_api import base as app_base
from riscv_tools.app_api import edit, envelope, spec_file
from riscv_tools.app_api.describe import describe
from riscv_tools.app_api.envelope import ApiError, Reply
from riscv_tools.app_api.yaml_doc import read_change
from riscv_tools.catalog_location import PLATFORM_FOLDER


def _base_folder(args: argparse.Namespace) -> Path:
    """Dá a pasta da base local em que um comando trabalha."""
    return Path(args.base) if args.base else app_base.default_base()


def _describe(args: argparse.Namespace) -> Reply:
    """Descreve o projeto de `--root`, ou a base local sem ele."""
    root = Path(args.root) if args.root else None
    if root is not None and (root / PLATFORM_FOLDER).is_dir():
        return describe(root, "workspace", args.described_board)
    return describe(
        app_base.require(_base_folder(args)), "base", args.described_board
    )


def cmd_describe(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools describe`.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos da linha de comando, com args.root, args.base e
        args.described_board.
    """
    envelope.run("describe", partial(_describe, args))


def _base(args: argparse.Namespace) -> Reply:
    """Executa uma ação na base local e a descreve."""
    folder = _base_folder(args)
    if args.action == "fetch":
        app_base.fetch(folder, args.source)
    elif args.action == "update":
        app_base.update(folder)
    return Reply(app_base.status(folder, remote=not args.no_remote))


def cmd_base(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools base status|fetch|update`.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos, com args.action, args.base, args.source e
        args.no_remote.
    """
    envelope.run(f"base.{args.action}", partial(_base, args))


def _apply_request(args: argparse.Namespace) -> edit.ApplyRequest:
    """Lê o documento do `platform apply`."""
    if not args.changes:
        raise ApiError("invalid_request", "apply needs --changes")
    text = (
        sys.stdin.read()
        if args.changes == "-"
        else Path(args.changes).read_text(encoding="utf-8")
    )
    fields = spec_file.read_request(text)
    changes: Any = fields.get("changes")
    revision: Any = fields.get("revision")
    if not isinstance(changes, list):
        raise ApiError("invalid_request", "changes must be a list")
    resolve: Any = fields.get("resolve", [])
    if not isinstance(resolve, list):
        raise ApiError("invalid_request", "resolve must be a list")
    return edit.ApplyRequest(
        tuple(read_change(item) for item in cast("list[Any]", changes)),
        None if revision is None else str(revision),
        bool(fields.get("derive", True)),
        args.dry_run,
        args.generate,
        tuple(str(item) for item in cast("list[Any]", resolve)),
    )


def _platform(args: argparse.Namespace) -> Reply:
    """Roda `platform show|apply|check` no workspace."""
    if not args.platform_file:
        raise ApiError("invalid_request", f"{args.action} needs --platform")
    root = Path(args.root or ".")
    if args.action == "show":
        return edit.show(root, args.platform_file)
    if args.action == "check":
        return edit.check(root, args.platform_file)
    return edit.apply(root, args.platform_file, _apply_request(args))


def run_platform(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools platform show|apply|check`.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos, com args.action, args.root, args.platform_file,
        args.changes, args.dry_run e args.generate.
    """
    envelope.run(f"platform.{args.action}", partial(_platform, args))
