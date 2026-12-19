"""Tests for `Tests` over the Platform or over Insper-RISC-V."""

from pathlib import Path

import pytest
from support import check_equal, check_in

from riscv_tools.board.runtime import boards_directories
from riscv_tools.ipxact.vlnv import library_of
from riscv_tools.platform_sync import rebase
from riscv_tools.process import QUICK, run_tool
from riscv_tools.project import Manifest, render_tests_help
from riscv_tools.repo_walk import module_folder
from riscv_tools.sources import ordered_sources

PLATFORM_MODULES = ("Common-Components", "Core")
IDENTITY = (
    "-c",
    "user.name=t",
    "-c",
    "user.email=t@example.invalid",
    "-c",
    "commit.gpgsign=false",
)


def _gitmodules(folder: Path, *names: str) -> None:
    """Declare the submodules of a folder."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / ".gitmodules").write_text(
        "".join(
            f'[submodule "{name}"]\n\tpath = {name}\n\turl = x\n'
            for name in names
        )
    )


def _repository(folder: Path, name: str, component: str, *needs: str) -> None:
    """Lay out a `paths.yaml` with one component and its source."""
    (folder / "src").mkdir(parents=True, exist_ok=True)
    (folder / "src" / f"{component}.vhd").write_text("")
    requires = f"    requires: [{', '.join(needs)}]\n" if needs else ""
    (folder / "paths.yaml").write_text(
        f"repository: {name}\nprovides:\n  {component}:\n"
        f"    sources: [src/{component}.vhd]\n{requires}"
    )


def _tests_over_the_platform(root: Path) -> Path:
    """Write a `Tests` checkout whose only submodule is the Platform."""
    _gitmodules(root, "Platform")
    _gitmodules(root / "Platform", *PLATFORM_MODULES)
    _repository(
        root / "Platform/Common-Components", "Common-Components", "utils"
    )
    _repository(
        root / "Platform/Core", "Core", "core", "Common-Components/utils"
    )
    _repository(root / "Platform", "Platform", "de0_cv_board", "Core/core")
    return root


def test_a_platform_top_resolves_from_a_root_that_mounts_it(
    tmp_path: Path,
) -> None:
    """The modules come from the `.gitmodules` of the Platform."""
    root = _tests_over_the_platform(tmp_path)
    check_equal(
        ordered_sources(root, ["Platform/de0_cv_board"]),
        [
            "Platform/Common-Components/src/utils.vhd",
            "Platform/Core/src/core.vhd",
            "Platform/src/de0_cv_board.vhd",
        ],
    )


def test_the_modules_and_the_boards_are_found_below_the_platform(
    tmp_path: Path,
) -> None:
    """A root with only the Platform finds its modules and catalog."""
    root = _tests_over_the_platform(tmp_path)
    (root / "Platform/boards").mkdir()
    check_equal(module_folder(root, "Core"), root / "Platform/Core")
    check_in(root / "Platform/boards", boards_directories([], root))


def test_the_platform_has_its_own_library() -> None:
    """The tops that live in the Platform have a VLNV library."""
    check_equal(library_of("Platform"), "platform")


def test_the_paths_of_a_platform_are_rebased_on_the_platform() -> None:
    """`platform sync --prefix Platform` moves every path below it."""
    config = {
        "paths": {"sources": ["src/test/modular/runtime/_exit.c"]},
        "sim": {"vhdl_sources": ["Core/src/core.vhd", "src/soc/soc.vhd"]},
    }
    result = rebase(config, "Platform")
    check_equal(
        result["sim"]["vhdl_sources"],
        ["Platform/Core/src/core.vhd", "Platform/src/soc/soc.vhd"],
    )
    check_equal(
        result["paths"]["sources"],
        ["Platform/src/test/modular/runtime/_exit.c"],
    )


def _git(folder: Path, *args: str) -> str:
    """Run git in a folder and give what it prints."""
    done = run_tool(
        ["git", "-C", str(folder), *IDENTITY, *args],
        check=True,
        capture_output=True,
        text=True,
        timeout=QUICK,
    )
    return str(done.stdout).strip()


def _commit(repo: Path, path: str, message: str) -> None:
    """Add or remove one file and commit the change."""
    _git(repo, "add", "--all", path)
    _git(repo, "commit", "-q", "-m", message)


def _removal_snippet() -> str:
    """Take from the help the lines that step back to the submodule."""
    manifest = Manifest("Demo", "demo", "demo-board", "Insper-RISC-V", "src/d")
    text = render_tests_help(
        "en",
        manifest,
        {
            "regions": [],
            "reserved": {"stdout": {"base": 0}, "tohost": {"base": 8}},
        },
    )
    start = text.index("     removal=")
    return text[start : text.index("     git -C Tests submodule update")]


@pytest.mark.parametrize("migrated", [False, True])
def test_the_help_reaches_the_tests_that_has_insper(
    tmp_path: Path, migrated: bool
) -> None:
    """Before and after `Tests` drops the submodule, it is there."""
    repo = tmp_path / "Tests"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "Insper-RISC-V").write_text("pinned\n")
    _commit(repo, "Insper-RISC-V", "add")
    if migrated:
        _git(repo, "checkout", "-q", "-b", "move")
        (repo / "Insper-RISC-V").unlink()
        _commit(repo, "Insper-RISC-V", "drop")
        _git(repo, "checkout", "-q", "main")
        _git(repo, "merge", "-q", "--no-ff", "-m", "merge", "move")
        (repo / "later").write_text("x\n")
        _commit(repo, "later", "later")
    run_tool(
        ["sh", "-e", "-c", _removal_snippet()],
        cwd=tmp_path,
        check=True,
        timeout=QUICK,
    )
    check_equal((repo / "Insper-RISC-V").read_text(), "pinned\n")
