"""The files of a downloaded repository are not trusted."""

from pathlib import Path

import pytest
from new_project_support import git, platform_source
from support import check, check_equal

from riscv_tools.new_project.fetch import MODULES, fetch_workspace


def _record(platform: Path, gitmodules: str) -> None:
    """Replace the `.gitmodules` of a repository and commit it."""
    (platform / ".gitmodules").write_text(gitmodules, encoding="utf-8")
    git(platform, "add", ".gitmodules")
    git(platform, "commit", "--quiet", "-m", "modules")


def test_a_submodule_path_of_a_clone_stays_inside(tmp_path: Path) -> None:
    """A `path = ../..` of a downloaded file removes nothing."""
    platform_source(tmp_path / "remote")
    platform = tmp_path / "remote/Platform"
    text = (platform / ".gitmodules").read_text(encoding="utf-8")
    text += '[submodule "x"]\n\tpath = ../../victim\n\turl = https://x\n'
    _record(platform, text)
    (tmp_path / "out/victim").mkdir(parents=True)
    with pytest.raises(ValueError, match="not a path inside"):
        fetch_workspace(str(platform), tmp_path / "out/hardware")
    check((tmp_path / "out/victim").is_dir())


def test_an_empty_gitmodules_is_not_an_error(tmp_path: Path) -> None:
    """A module with an empty `.gitmodules` is downloaded."""
    platform_source(tmp_path / "remote")
    module = tmp_path / "remote" / MODULES[0]
    _record(module, "")
    head = git(module, "rev-parse", "HEAD")
    platform = tmp_path / "remote/Platform"
    entry = f"160000,{head},{MODULES[0]}"
    git(platform, "update-index", "--add", "--cacheinfo", entry)
    git(platform, "commit", "--quiet", "-m", "bump")
    fetch_workspace(str(platform), tmp_path / "hardware")
    check((tmp_path / "hardware" / MODULES[0] / ".gitmodules").is_file())


@pytest.mark.parametrize(
    "source",
    ["ext::sh -c id", "git://example.com/P.git", "https://x/P\n\tpath = y"],
)
def test_the_platform_address_is_checked(tmp_path: Path, source: str) -> None:
    """The first address is checked like the ones of the modules."""
    with pytest.raises(ValueError, match="https or ssh"):
        fetch_workspace(source, tmp_path / "hardware")
    check(not (tmp_path / "hardware").exists())


def test_a_submodule_name_with_a_space_is_read(tmp_path: Path) -> None:
    """The name and the path of a section are not split at a space."""
    platform_source(tmp_path / "remote")
    platform = tmp_path / "remote/Platform"
    text = (platform / ".gitmodules").read_text(encoding="utf-8")
    text += '[submodule "my mod"]\n\tpath = my dir\n\turl = https://x\n'
    head = git(platform, "rev-parse", "HEAD")
    entry = f"160000,{head},my dir"
    git(platform, "update-index", "--add", "--cacheinfo", entry)
    _record(platform, text)
    fetch_workspace(str(platform), tmp_path / "hardware")
    clone = tmp_path / "hardware/Platform"
    check_equal(git(clone, "config", "submodule.my mod.ignore"), "all")


@pytest.mark.parametrize(
    "url", ["https://x/a b", "https://x/a\n\t\tmore", "https://x/a\tb"]
)
def test_a_module_address_with_blanks_is_refused(
    tmp_path: Path, url: str
) -> None:
    """A module address is checked before git reads it."""
    platform_source(tmp_path / "remote")
    platform = tmp_path / "remote/Platform"
    text = (platform / ".gitmodules").read_text(encoding="utf-8")
    old = f"url = {tmp_path / 'remote' / MODULES[0]}\n"
    _record(platform, text.replace(old, f"url = {url}\n"))
    with pytest.raises(ValueError, match="only https"):
        fetch_workspace(str(platform), tmp_path / "hardware")
