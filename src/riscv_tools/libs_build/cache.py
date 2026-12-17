"""The cache of generated libraries, one folder per key, with a lock."""

import fcntl
import shutil
import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from riscv_tools.libs_build.key import CacheKey, LibsBuildError
from riscv_tools.libs_build.stamp import verify


class Cache:
    """A folder of generated libraries.

    Parameters
    ----------
    root : Path
        The folder, created when it is first written.
    """

    def __init__(self, root: Path) -> None:
        self.root = root

    def folder_of(self, key: CacheKey) -> Path:
        """Name the folder that holds the libraries of a key.

        Parameters
        ----------
        key : CacheKey
            The key.

        Returns
        -------
        Path
            The folder, which may not exist.
        """
        return self.root / key.folder_name()

    def lookup(self, key: CacheKey) -> Path | None:
        """Find the libraries of a key, checking them.

        Parameters
        ----------
        key : CacheKey
            The key.

        Returns
        -------
        Path or None
            The folder when its stamp is the key and every library has
            the hash of the stamp; None otherwise.
        """
        folder = self.folder_of(key)
        if folder.is_dir() and not verify(folder, key):
            return folder
        return None

    @contextmanager
    def locked(self, key: CacheKey) -> Generator[None]:
        """Hold the lock of a key, so that one process generates it.

        Parameters
        ----------
        key : CacheKey
            The key.

        Yields
        ------
        None
            While the lock is held; others of the same key wait.
        """
        self.root.mkdir(parents=True, exist_ok=True)
        path = self.root / f".{key.folder_name()}.lock"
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

    def publish(self, key: CacheKey, scratch: Path) -> Path:
        """Check a generated folder and put it in the place of its key.

        Parameters
        ----------
        key : CacheKey
            The key.
        scratch : Path
            The folder `libs-build` wrote.

        Returns
        -------
        Path
            The folder of the key.

        Raises
        ------
        LibsBuildError
            The folder is not the one of the key.
        """
        problems = verify(scratch, key)
        if problems:
            raise LibsBuildError(
                "libs-build left a folder that is not the one asked for: "
                + "; ".join(problems)
            )
        final = self.folder_of(key)
        if final.exists():
            shutil.rmtree(final)
        scratch.rename(final)
        return final
