"""Generate the libraries of a key with `libs-build`, once per key."""

import shutil
import sys
from collections.abc import Callable
from pathlib import Path

from riscv_tools.libs_build.cache import Cache
from riscv_tools.libs_build.key import CacheKey, LibsBuildError
from riscv_tools.process import NO_LIMIT, allow_only, run_tool

BUILDER = "libs-build"
Builder = Callable[[CacheKey, Path], None]


def run_builder(program: str = BUILDER) -> Builder:
    """Make the function that runs the generator of the image.

    Parameters
    ----------
    program : str, optional
        The generator, by name or absolute path.

    Returns
    -------
    Callable
        A function that takes the key and the output folder and runs
        `libs-build --march --mabi --width --out`.
    """

    def build(key: CacheKey, out: Path) -> None:
        """Run the generator for one key.

        Parameters
        ----------
        key : CacheKey
            The key.
        out : Path
            The folder `libs-build` writes.

        Raises
        ------
        LibsBuildError
            The generator exits with a status other than zero.
        """
        done = run_tool(
            [
                program,
                "--march",
                key.march,
                "--mabi",
                key.mabi,
                "--width",
                str(key.width),
                "--out",
                out,
            ],
            check=False,
            allowed=allow_only(program),
            timeout=NO_LIMIT,
        )
        if done.returncode:
            raise LibsBuildError(
                f"{program} failed with status {done.returncode} for "
                f"{key.march}/{key.mabi}"
            )

    return build


def ensure(cache: Cache, key: CacheKey, builder: Builder) -> Path:
    """Give the folder of a key, generating it when it is not cached.

    Two processes that ask for the same key at the same time generate
    it once: the second waits for the lock and then finds the folder.

    Parameters
    ----------
    cache : Cache
        The cache.
    key : CacheKey
        The key.
    builder : Builder
        What generates the libraries into a folder.

    Returns
    -------
    Path
        The folder of the key.
    """
    found = cache.lookup(key)
    if found is not None:
        return found
    with cache.locked(key):
        found = cache.lookup(key)
        if found is not None:
            return found
        print(
            f"generating the libraries of {key.march}/{key.mabi} "
            "(about 2 minutes the first time)",
            file=sys.stderr,
        )
        scratch = cache.scratch()
        try:
            builder(key, scratch)
            return cache.publish(key, scratch)
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
