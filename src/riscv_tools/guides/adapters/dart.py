"""Dart e Flutter: `dart format` e `dart analyze`."""

import json
import os
import shutil
from pathlib import Path
from typing import cast
from urllib.parse import urlsplit
from urllib.request import url2pathname

from riscv_tools.guides import parsers
from riscv_tools.guides.model import Context, Finding, ToolSpec
from riscv_tools.process import NO_LIMIT, run_tool

LANGUAGE = "dart"
_OPTIONS = "analysis_options.yaml"
# Pastas que o `dart analyze` não precisa ler e que só pesam na cópia.
_SKIPPED = frozenset({".git", "node_modules"})
# Da `.dart_tool` só interessam os arquivos soltos e o código gerado.
_TOOL_FOLDER = ".dart_tool"
_TOOL_KEPT = frozenset({"flutter_gen"})


def packages(ctx: Context) -> list[str]:
    """Lista as pastas que têm um pacote Dart ou Flutter.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.

    Returns
    -------
    list of str
        As pastas de cada `pubspec.yaml`, relativas à raiz.
    """
    return [
        path.rpartition("/")[0] or "."
        for path in ctx.files.get(LANGUAGE, [])
        if path.rsplit("/", 1)[-1] == "pubspec.yaml"
    ]


def _guide_folder(root: Path, package: str) -> str:
    """Escolhe a referência de um pacote, Flutter ou Dart puro.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    package : str
        A pasta do pacote.

    Returns
    -------
    str
        `flutter` quando o pubspec depende do SDK do Flutter, senão
        `dart`.
    """
    text = (root / package / "pubspec.yaml").read_text()
    return "flutter" if "sdk: flutter" in text else "dart"


def _walked(here: Path, name: str) -> bool:
    """Diz se uma subpasta entra na cópia do repositório.

    Parameters
    ----------
    here : Path
        A pasta que a contém.
    name : str
        O nome da subpasta.

    Returns
    -------
    bool
        Falso para o que o `dart analyze` não lê, como o `.git`, a saída
        `build` de um pacote e o cache dentro de `.dart_tool`.
    """
    if here.name == _TOOL_FOLDER:
        return name in _TOOL_KEPT
    if name == "build" and (here / "pubspec.yaml").is_file():
        return False
    return name not in _SKIPPED


def _copy_entry(source: Path, target: Path, root: Path, mirror: Path) -> None:
    """Copia um arquivo ou refaz um link, sem sair do repositório.

    Um link para dentro do repositório vira um link relativo para o
    mesmo lugar na cópia. Um link para fora não é seguido nem recriado.

    Parameters
    ----------
    source : Path
        A entrada no repositório.
    target : Path
        O lugar dela na cópia.
    root : Path
        A raiz do repositório, já resolvida.
    mirror : Path
        A raiz da cópia.
    """
    if source.is_symlink():
        linked = source.resolve()
        if linked.is_relative_to(root):
            aimed = mirror / linked.relative_to(root)
            target.symlink_to(os.path.relpath(aimed, target.parent))
    elif source.is_file():
        shutil.copyfile(source, target)


def _anchored(uri: str, base: Path, root: Path) -> str:
    """Fixa um caminho relativo que aponta para fora do repositório.

    Parameters
    ----------
    uri : str
        O `rootUri` de um pacote no `package_config.json`.
    base : Path
        A pasta `.dart_tool` original.
    root : Path
        A raiz do repositório, já resolvida.

    Returns
    -------
    str
        O próprio `uri` quando é absoluto ou fica dentro do repositório,
        senão a forma `file:` do caminho original.
    """
    if urlsplit(uri).scheme:
        return uri
    aimed = (base / url2pathname(uri)).resolve()
    return uri if aimed.is_relative_to(root) else aimed.as_uri()


def _anchor_packages(copy: Path, base: Path, root: Path) -> None:
    """Ajusta o `package_config.json` copiado para a nova posição.

    Parameters
    ----------
    copy : Path
        O `package_config.json` da cópia.
    base : Path
        A pasta `.dart_tool` original.
    root : Path
        A raiz do repositório, já resolvida.
    """
    try:
        data = json.loads(copy.read_text())
        for entry in cast("list[dict[str, str]]", data["packages"]):
            entry["rootUri"] = _anchored(entry["rootUri"], base, root)
    except ValueError, KeyError, TypeError:
        # Um arquivo que o `pub` não escreveu fica como está, e o
        # `dart analyze` é quem reclama dele.
        return
    copy.write_text(json.dumps(data))


def mirror_tree(ctx: Context) -> Path:
    """Copia o repositório para a pasta temporária uma vez por execução.

    Só entra o que o `dart analyze` lê.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.

    Returns
    -------
    Path
        A raiz da cópia, com o nome da pasta do repositório.
    """
    root = ctx.root.resolve()
    scratch = ctx.scratch.resolve()
    mirror = scratch / "dart" / root.name
    if mirror.exists():
        return mirror
    for current, folders, names in os.walk(root):
        here = Path(current)
        target = mirror / here.relative_to(root)
        target.mkdir(parents=True, exist_ok=True)
        folders[:] = [
            name
            for name in folders
            if _walked(here, name) and here / name != scratch
        ]
        links = [name for name in folders if (here / name).is_symlink()]
        for name in [*links, *names]:
            _copy_entry(here / name, target / name, root, mirror)
        config = target / "package_config.json"
        if here.name == _TOOL_FOLDER and config.is_file():
            _anchor_packages(config, here, root)
    return mirror


def _run_analyze(ctx: Context, folder: Path) -> tuple[int, str]:
    """Roda o `dart analyze` numa pasta.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.
    folder : Path
        A pasta do pacote, no repositório ou na cópia.

    Returns
    -------
    tuple of int and str
        O código de saída e o que a ferramenta imprimiu.
    """
    done = run_tool(
        ["dart", "analyze", "--fatal-infos", *ctx.arguments("dart-analyze")],
        cwd=folder,
        capture_output=True,
        text=True,
        check=False,
        timeout=NO_LIMIT,
    )
    return done.returncode, done.stdout + done.stderr


def _analyze_copy(ctx: Context, package: str) -> tuple[int, str]:
    """Analisa na cópia um pacote que não tem as próprias opções.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.
    package : str
        A pasta do pacote.

    Returns
    -------
    tuple of int and str
        O código de saída e a saída, com os caminhos da cópia trocados
        pelos do repositório.
    """
    mirror = mirror_tree(ctx)
    options = mirror / package / _OPTIONS
    reference = ctx.reference(_guide_folder(ctx.root, package), _OPTIONS)
    options.unlink(missing_ok=True)
    shutil.copyfile(reference, options)
    try:
        status, text = _run_analyze(ctx, mirror / package)
    finally:
        options.unlink()
    return status, text.replace(str(mirror), str(ctx.root.resolve()))


def _analyze(ctx: Context, package: str) -> list[Finding]:
    """Roda o `dart analyze` num pacote com as opções de referência.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.
    package : str
        A pasta do pacote.

    Returns
    -------
    list of Finding
        Os diagnósticos. Um pacote sem `analysis_options.yaml` é
        analisado numa cópia que recebe o arquivo de referência, e nada
        é escrito na árvore do usuário.
    """
    folder = ctx.root / package
    if (folder / _OPTIONS).exists():
        status, text = _run_analyze(ctx, folder)
    else:
        status, text = _analyze_copy(ctx, package)
    if not status:
        return []
    found = parsers.dart_analyze_lines(text) or parsers.raw_tail(text)
    return [
        f._replace(path=_placed(package, f.path)) if f.path else f
        for f in found
    ]


def _placed(package: str, path: str) -> str:
    """Põe o caminho de um achado em relação à raiz do repositório.

    Parameters
    ----------
    package : str
        A pasta do pacote analisado.
    path : str
        O caminho como o `dart analyze` o escreveu.

    Returns
    -------
    str
        O caminho com a pasta do pacote na frente, ou o próprio caminho
        quando é absoluto.
    """
    if package == "." or Path(path).is_absolute():
        return path
    return f"{package}/{path}"


def _analyze_all(ctx: Context) -> list[Finding]:
    """Roda o `dart analyze` em todos os pacotes.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.

    Returns
    -------
    list of Finding
        Os diagnósticos de todos os pacotes.
    """
    return [f for package in packages(ctx) for f in _analyze(ctx, package)]


def specs(ctx: Context) -> list[ToolSpec]:
    """Lista as ferramentas dos guias de Dart e de Flutter.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.

    Returns
    -------
    list of ToolSpec
        O `dart format` nos fontes e o `dart analyze` em cada pacote.
    """
    files = [f for f in ctx.files.get(LANGUAGE, []) if f.endswith(".dart")]
    extra = ctx.arguments("dart-format")
    format_command = ["dart", "format", "-o", "none", *extra]
    formatter = ToolSpec(
        "dart-format",
        LANGUAGE,
        "dart",
        [*format_command, "--set-exit-if-changed", *files],
        parsers.listed_files(
            "not formatted by dart format", "format", "Changed "
        ),
        fix=["dart", "format", *extra, *files],
    )
    analyzer = ToolSpec(
        "dart-analyze",
        LANGUAGE,
        "dart",
        ["dart", "analyze"],
        parsers.dart_analyze_lines,
        call=lambda: _analyze_all(ctx),
    )
    return [formatter, analyzer] if files else [analyzer]
