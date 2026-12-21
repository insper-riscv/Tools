"""Gera a referência de opções a partir do leitor de argumentos."""

import argparse
from typing import cast

from riscv_tools.cli.parser import build_parser

_TEST = "tests/test_options_reference.py"
_REGEN = f"UPDATE_OPTIONS_REFERENCE=1 uv run pytest {_TEST}"
_PT_LINK = "🌐 [Português](command-options.md)"
_EN_LINK = "🌐 [Português](../pt-br/command-options.md)"
_HEAD = {
    "pt-br": (
        "# Opções por comando\n\n"
        f"{_PT_LINK} · [English](../en/command-options.md)\n\n"
        "Este documento é gerado a partir do leitor de argumentos do "
        f"`riscv-tools`, e o teste `{_TEST}` confere que ele está "
        "atualizado. O texto de cada opção é o do `--help`, em inglês. "
        f"Para regenerar, rode `{_REGEN}`.\n\n"
        "## 1. Opções globais\n\n"
    ),
    "en": (
        "# Options per command\n\n"
        f"{_EN_LINK} · [English](command-options.md)\n\n"
        "This document is generated from the argument parser of "
        f"`riscv-tools`, and the test `{_TEST}` checks that it is up to "
        "date. The text of each option is the one of `--help`. "
        f"To regenerate, run `{_REGEN}`.\n\n"
        "## 1. Global options\n\n"
    ),
}
_COMMANDS = {"pt-br": "## 2. Comandos", "en": "## 2. Commands"}
_COLUMNS = {
    "pt-br": "| Opção | Valor | Descrição |\n| :--- | :--- | :--- |\n",
    "en": "| Option | Value | Description |\n| :--- | :--- | :--- |\n",
}
_DEFAULT = {"pt-br": "padrão", "en": "default"}
_LICENSE = {"pt-br": "Licenciado sob a", "en": "Licensed under the"}
_COPYRIGHT = (
    "\n---\n\nCopyright 2026 Insper. {} "
    "[Apache License, Version 2.0](../../LICENSE).\n"
)


def _actions(parser: argparse.ArgumentParser) -> list[argparse.Action]:
    """Lista as ações que o argparse guarda num leitor."""
    return cast(list[argparse.Action], vars(parser)["_actions"])


def _cell(text: str) -> str:
    """Prepara um texto de célula, com no máximo um dois-pontos."""
    flat = " ".join(text.split()).replace("|", "\\|")
    return flat.replace(": ", " = ") if flat.count(":") > 1 else flat


def _is_subparsers(action: argparse.Action) -> bool:
    """Diz se a ação é a que guarda os subcomandos."""
    return not action.option_strings and isinstance(action.choices, dict)


def _value(action: argparse.Action) -> str:
    """Descreve o valor que a opção recebe."""
    if action.nargs == 0:
        return ""
    if action.choices:
        return " ".join(f"`{c}`" for c in action.choices)
    name = action.metavar or action.dest.upper()
    return f"`{name}`" if isinstance(name, str) else ""


def _row(action: argparse.Action, lang: str) -> str:
    """Escreve a linha de uma opção ou de um argumento posicional."""
    flags = ", ".join(action.option_strings) or action.dest
    text = _cell(action.help or "")
    shown = action.default not in (None, False, argparse.SUPPRESS)
    if action.option_strings and shown:
        text += f" ({_DEFAULT[lang]} `{action.default}`)"
    return f"| `{flags}` | {_value(action)} | {text} |\n"


def _table(parser: argparse.ArgumentParser, lang: str) -> str:
    """Monta a tabela das opções e dos argumentos de um leitor."""
    rows = [
        _row(action, lang)
        for action in _actions(parser)
        if not _is_subparsers(action)
        and action.dest != "help"
        and action.help != argparse.SUPPRESS
    ]
    return _COLUMNS[lang] + "".join(rows) if rows else ""


def _walk(
    parser: argparse.ArgumentParser, path: list[str]
) -> list[tuple[list[str], argparse.ArgumentParser]]:
    """Lista cada subcomando, na ordem em que foi registrado."""
    found: list[tuple[list[str], argparse.ArgumentParser]] = []
    for action in _actions(parser):
        if not _is_subparsers(action):
            continue
        kids = cast(dict[str, argparse.ArgumentParser], action.choices)
        for name, child in kids.items():
            found.append(([*path, name], child))
            found.extend(_walk(child, [*path, name]))
    return found


def render(lang: str) -> str:
    """Gera o documento de uma língua, `pt-br` ou `en`."""
    parser = build_parser()
    out = [_HEAD[lang], _table(parser, lang), "\n", _COMMANDS[lang], "\n"]
    for number, (path, child) in enumerate(_walk(parser, []), start=1):
        out.append(f"\n### 2.{number}. `{' '.join(path)}`\n\n")
        out.append(_table(child, lang) or "-\n")
    out.append(_COPYRIGHT.format(_LICENSE[lang]))
    return "".join(out)
