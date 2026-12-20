"""Baixa o espaço de trabalho em que um projeto novo é montado.

O espaço de trabalho põe a base comum `Platform` e os quatro módulos
lado a lado, listados como submódulos. O commit de cada módulo é o que a
`Platform` registra para ele, que é a trava de um projeto novo.
"""

import re
import subprocess
from pathlib import Path

from riscv_tools.catalog_location import PLATFORM_FOLDER
from riscv_tools.contained_path import contained
from riscv_tools.process import QUICK, External, run_tool
from riscv_tools.repo_walk import submodule_urls

DEFAULT_SOURCE = "https://github.com/insper-riscv/Platform.git"
WORKSPACE_FOLDER = "hardware"
MODULES = ("Common-Components", "Core", "Memory", "Peripherals")
_SHA = re.compile(r"[0-9a-f]{40}")
# Espaços e caracteres de controle, que um endereço não leva.
_BLANK = re.compile(r"[\s\x00-\x1f\x7f]")
# Formas aceitas do endereço da `Platform`, além de uma pasta local.
_REMOTE = re.compile(r"(?:https://|ssh://|[\w.-]+@[\w.-]+:(?!:))[^\s]+")


def _git(folder: Path, *args: str) -> str:
    """Executa um comando `git` numa pasta e devolve o que ele imprime.

    Parameters
    ----------
    folder : Path
        A pasta de trabalho.
    *args : str
        Os argumentos do `git`.

    Returns
    -------
    str
        A saída padrão.

    Raises
    ------
    subprocess.CalledProcessError
        Se o `git` falhar.
    """
    done = run_tool(
        ["git", "-C", str(folder), *args],
        check=True,
        stdout=subprocess.PIPE,
        text=True,
        timeout=QUICK,
    )
    return done.stdout


def _module_url(url: str, source: str) -> str:
    """Valida o endereço que a `Platform` dá para um módulo.

    Parameters
    ----------
    url : str
        O endereço no `.gitmodules` da `Platform`.
    source : str
        O endereço de onde a própria `Platform` veio.

    Returns
    -------
    str
        O mesmo endereço.

    Raises
    ------
    ValueError
        Se não for um endereço `https` e a `Platform` não tiver vindo de
        uma pasta deste computador, ou se tiver quebra de linha (ou,
        num endereço `https`, qualquer espaço ou caractere de controle).
    """
    local = Path(source).is_dir() and Path(url).is_dir()
    if local and not {"\n", "\r"} & set(url):
        return url
    if url.startswith("https://") and _BLANK.search(url) is None:
        return url
    raise ValueError(
        f"the Platform names {url!r} for a module; only https addresses "
        "are accepted"
    )


def _platform_url(source: str) -> str:
    """Valida o endereço de onde a `Platform` é baixada.

    Parameters
    ----------
    source : str
        O endereço que o usuário informou.

    Returns
    -------
    str
        O mesmo endereço.

    Raises
    ------
    ValueError
        Se não for `https`, `ssh` ou uma pasta deste computador, ou se
        tiver quebra de linha.
    """
    safe = "\n" not in source and "\r" not in source
    if safe and (_REMOTE.fullmatch(source) or Path(source).is_dir()):
        return source
    raise ValueError(
        f"{source!r} is not an https or ssh address, nor a local folder"
    )


def pinned_modules(platform: Path, source: str) -> dict[str, tuple[str, str]]:
    """Lê os módulos que a `Platform` registra.

    Parameters
    ----------
    platform : Path
        O checkout da `Platform`.
    source : str
        O endereço de onde ela veio.

    Returns
    -------
    dict of {str: tuple of (str, str)}
        Para cada módulo, o endereço e o commit.

    Raises
    ------
    ValueError
        Se um módulo não for submódulo da `Platform`.
    """
    urls = submodule_urls(platform)
    found: dict[str, tuple[str, str]] = {}
    for name in MODULES:
        entry = _git(platform, "ls-tree", "HEAD", "--", name).split()
        sha = entry[2] if entry[:2] == ["160000", "commit"] else ""
        if name not in urls or _SHA.fullmatch(sha) is None:
            raise ValueError(f"the Platform has no submodule {name}")
        found[name] = (_module_url(urls[name], source), sha)
    return found


def _checkout(folder: Path, url: str, sha: str) -> None:
    """Baixa um commit de um repositório, sem os submódulos.

    Os submódulos de um módulo são o `Common-Components`, que o espaço
    de trabalho já tem uma vez ao lado dos módulos; uma cópia dentro de
    cada módulo seria duplicada, por isso as pastas deles são removidas.

    Parameters
    ----------
    folder : Path
        Pasta a criar.
    url : str
        Endereço do repositório.
    sha : str
        O commit.
    """
    folder.mkdir()
    _git(folder, "init", "--quiet")
    _git(folder, "remote", "add", "origin", "--", url)
    _git(folder, "fetch", "--quiet", "--depth", "1", "origin", sha)
    _git(folder, "checkout", "--quiet", "--detach", "FETCH_HEAD")
    _hide_submodules(folder)


def _module_paths(folder: Path) -> str:
    """Lista as entradas `path` do `.gitmodules` de um clone.

    Parameters
    ----------
    folder : Path
        O clone.

    Returns
    -------
    str
        Para cada entrada, a chave, uma quebra de linha, o valor e um
        NUL; vazio quando não há nenhuma.

    Raises
    ------
    subprocess.CalledProcessError
        Se o `git` falhar por outro motivo.
    """
    try:
        return _git(
            folder,
            "config",
            "--null",
            "-f",
            ".gitmodules",
            "--get-regexp",
            r"\.path$",
        )
    except subprocess.CalledProcessError as error:
        # O `git config` sai com 1 quando nenhuma chave combina.
        if error.returncode != 1:
            raise
        return ""


def _hide_submodules(folder: Path) -> None:
    """Remove as pastas vazias dos submódulos de um clone.

    Um clone tem uma pasta vazia para cada submódulo que registra. Elas
    pareceriam uma segunda cópia do que o espaço de trabalho já tem, por
    isso são removidas e o git é instruído a ignorar a ausência delas.

    Parameters
    ----------
    folder : Path
        O clone.

    Raises
    ------
    ValueError
        Se o caminho de um submódulo do clone levar para fora dele.
    """
    if not (folder / ".gitmodules").is_file():
        return
    for entry in _module_paths(folder).split("\0")[:-1]:
        key, _, path = entry.partition("\n")
        name = key.removeprefix("submodule.").removesuffix(".path")
        mount = contained(folder, path)
        if mount.is_dir() and not any(mount.iterdir()):
            mount.rmdir()
        _git(folder, "config", f"submodule.{name}.ignore", "all")
        _git(folder, "update-index", "--skip-worktree", "--", path)


def _gitmodules(modules: dict[str, str]) -> str:
    """Escreve o `.gitmodules` do espaço de trabalho.

    Raises
    ------
    ValueError
        Se um endereço tiver quebra de linha, que acrescentaria
        diretivas.
    """
    if any("\n" in url or "\r" in url for url in modules.values()):
        raise ValueError("a module address has a line break")
    return "".join(
        f'[submodule "{name}"]\n\tpath = {name}\n\turl = {url}\n'
        for name, url in modules.items()
    )


def fetch_workspace(source: str, target: Path) -> None:
    """Cria o espaço de trabalho de um projeto novo.

    Parameters
    ----------
    source : str
        Endereço do repositório da `Platform` (uma URL ou um caminho
        local).
    target : Path
        Pasta a criar, um repositório git novo sem commits.

    Raises
    ------
    FileExistsError
        Se a pasta já existir.
    ValueError
        Se o endereço for recusado ou a `Platform` não registrar os
        quatro módulos.
    subprocess.CalledProcessError
        Se o `git` falhar.
    """
    _platform_url(source)
    if target.exists():
        raise FileExistsError(f"{target} already exists")
    target.mkdir(parents=True)
    _git(target, "init", "--quiet")
    platform = target / PLATFORM_FOLDER
    run_tool(
        ["git", "clone", "--quiet", "--depth", "1"],
        external=External((source, platform), dashdash=True),
        check=True,
        timeout=QUICK,
    )
    modules = pinned_modules(platform, source)
    _hide_submodules(platform)
    for name, (url, sha) in modules.items():
        _checkout(target / name, url, sha)
    urls = {PLATFORM_FOLDER: source} | {n: u for n, (u, _) in modules.items()}
    (target / ".gitmodules").write_text(_gitmodules(urls), encoding="utf-8")
    (target / ".gitignore").write_text("build/\nlogs/\n", encoding="utf-8")
    _git(
        target,
        "-c",
        "advice.addEmbeddedRepo=false",
        "add",
        "--",
        ".gitignore",
        ".gitmodules",
        *urls,
    )
    _git(target, "submodule", "--quiet", "absorbgitdirs")
    _git(target, "submodule", "--quiet", "init")
