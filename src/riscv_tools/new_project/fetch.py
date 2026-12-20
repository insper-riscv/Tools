"""Download the workspace a new project is built in.

The workspace puts the common base `Platform` and the four modules side
by side, listed as submodules. The commit of each module is the one the
`Platform` records for it, which is the lock of a new project.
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
    """Run one `git` command in a folder and give what it prints.

    Parameters
    ----------
    folder : Path
        The working folder.
    *args : str
        The arguments of `git`.

    Returns
    -------
    str
        The standard output.

    Raises
    ------
    subprocess.CalledProcessError
        If `git` fails.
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
    """Check the address the `Platform` gives for a module.

    Parameters
    ----------
    url : str
        The address in the `.gitmodules` of the `Platform`.
    source : str
        The address the `Platform` itself came from.

    Returns
    -------
    str
        The same address.

    Raises
    ------
    ValueError
        If it is not an `https` address and the `Platform` did not come
        from a folder of this computer, or if it has a line break (or,
        for an `https` address, any space or control character).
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
    """Check the address the `Platform` is downloaded from.

    Parameters
    ----------
    source : str
        The address the user gave.

    Returns
    -------
    str
        The same address.

    Raises
    ------
    ValueError
        If it is not `https`, `ssh` or a folder of this computer, or has
        a line break.
    """
    safe = "\n" not in source and "\r" not in source
    if safe and (_REMOTE.fullmatch(source) or Path(source).is_dir()):
        return source
    raise ValueError(
        f"{source!r} is not an https or ssh address, nor a local folder"
    )


def pinned_modules(platform: Path, source: str) -> dict[str, tuple[str, str]]:
    """Read the modules the `Platform` records.

    Parameters
    ----------
    platform : Path
        The checkout of the `Platform`.
    source : str
        The address it came from.

    Returns
    -------
    dict of {str: tuple of (str, str)}
        For each module, its address and its commit.

    Raises
    ------
    ValueError
        If a module is not a submodule of the `Platform`.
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
    """Download one commit of a repository, without its submodules.

    The submodules of a module are the `Common-Components`, which the
    workspace already holds once next to the modules; a copy inside each
    module would be a duplicate, so their folders are removed.

    Parameters
    ----------
    folder : Path
        Folder to create.
    url : str
        Address of the repository.
    sha : str
        The commit.
    """
    folder.mkdir()
    _git(folder, "init", "--quiet")
    _git(folder, "remote", "add", "origin", "--", url)
    _git(folder, "fetch", "--quiet", "--depth", "1", "origin", sha)
    _git(folder, "checkout", "--quiet", "--detach", "FETCH_HEAD")
    _hide_submodules(folder)


def _module_paths(folder: Path) -> str:
    """List the `path` entries of the `.gitmodules` of a clone.

    Parameters
    ----------
    folder : Path
        The clone.

    Returns
    -------
    str
        For each entry, the key, a line break, the value and a NUL;
        empty without any.

    Raises
    ------
    subprocess.CalledProcessError
        If `git` fails for another reason.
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
    """Remove the empty folders of the submodules of a clone.

    A clone has an empty folder for each submodule it records. They
    would look like a second copy of what the workspace already holds,
    so they are removed and git is told to ignore their absence.

    Parameters
    ----------
    folder : Path
        The clone.

    Raises
    ------
    ValueError
        If a submodule path of the clone leads outside of it.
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
    """Write the `.gitmodules` of the workspace.

    Raises
    ------
    ValueError
        If an address has a line break, which would add directives.
    """
    if any("\n" in url or "\r" in url for url in modules.values()):
        raise ValueError("a module address has a line break")
    return "".join(
        f'[submodule "{name}"]\n\tpath = {name}\n\turl = {url}\n'
        for name, url in modules.items()
    )


def fetch_workspace(source: str, target: Path) -> None:
    """Create the workspace of a new project.

    Parameters
    ----------
    source : str
        Address of the `Platform` repository (a URL or a local path).
    target : Path
        Folder to create, a new git repository without commits.

    Raises
    ------
    FileExistsError
        If the folder already exists.
    ValueError
        If the address is refused or the `Platform` does not record the
        four modules.
    subprocess.CalledProcessError
        If `git` fails.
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
