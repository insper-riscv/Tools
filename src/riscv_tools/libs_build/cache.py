"""The cache of generated libraries, one folder per key, with a lock."""

import fcntl
import shutil
import tempfile
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path

from riscv_tools.libs_build.key import LibsBuildError

# Os problemas de uma pasta que deveria ser a de uma chave.
Check = Callable[[Path], list[str]]


class Cache:
    """A folder of generated libraries.

    Parameters
    ----------
    root : Path
        The folder, created when it is first written.
    """

    def __init__(self, root: Path) -> None:
        self.root = root

    def folder_of(self, name: str) -> Path:
        """Name the folder of an entry.

        Parameters
        ----------
        name : str
            The folder name of a key.

        Returns
        -------
        Path
            The folder, which may not exist.
        """
        return self.root / name

    def lookup(self, name: str, check: Check) -> Path | None:
        """Find an entry, checking it.

        Parameters
        ----------
        name : str
            The folder name of a key.
        check : Check
            Gives the problems of the folder, an empty list when none.

        Returns
        -------
        Path or None
            The folder when it has no problem; None otherwise.
        """
        folder = self.folder_of(name)
        if not folder.is_dir():
            return None
        try:
            problems = check(folder)
        except OSError:
            # Outro processo trocou a pasta durante a conferência.
            return None
        return None if problems else folder

    @contextmanager
    def locked(self, name: str) -> Generator[None]:
        """Hold the lock of an entry, so that one process generates it.

        Parameters
        ----------
        name : str
            The folder name of a key.

        Yields
        ------
        None
            While the lock is held; others of the same key wait.
        """
        self.root.mkdir(parents=True, exist_ok=True)
        path = self.root / f".{name}.lock"
        with path.open("a", encoding="utf-8") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(stream, fcntl.LOCK_UN)

    def scratch(self) -> Path:
        """Make an empty folder in the cache for a generation.

        Returns
        -------
        Path
            The folder, on the same file system as the final ones, so
            that renaming it into place is atomic.
        """
        self.root.mkdir(parents=True, exist_ok=True)
        return Path(tempfile.mkdtemp(prefix=".tmp-", dir=self.root))

    def publish(self, name: str, scratch: Path, check: Check) -> Path:
        """Check a generated folder and put it in its place.

        Parameters
        ----------
        name : str
            The folder name of the key.
        scratch : Path
            The folder the generator wrote.
        check : Check
            Gives the problems of the folder.

        Returns
        -------
        Path
            The folder of the key.

        Raises
        ------
        LibsBuildError
            The folder has a problem.
        """
        problems = check(scratch)
        if problems:
            raise LibsBuildError(
                "the generator left a folder that is not the one asked "
                "for: " + "; ".join(problems)
            )
        final = self.folder_of(name)
        if final.exists():
            self._swap(scratch, final)
        else:
            scratch.rename(final)
        return final

    def _swap(self, scratch: Path, final: Path) -> None:
        """Replace a folder without removing it under its own name."""
        old = Path(tempfile.mkdtemp(prefix=".old-", dir=self.root))
        final.rename(old / final.name)
        try:
            scratch.rename(final)
        except OSError:
            (old / final.name).rename(final)
            raise
        finally:
            shutil.rmtree(old)
