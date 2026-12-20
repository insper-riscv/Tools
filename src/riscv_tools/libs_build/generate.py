"""Generate the libraries of a key with a generator, once per key."""

import re
import shutil
import sys
from collections.abc import Callable
from pathlib import Path

from riscv_tools.libs_build.cache import Cache, Check
from riscv_tools.libs_build.key import CacheKey, LibsBuildError
from riscv_tools.process import (
    NO_LIMIT,
    allow_only,
    clean_environment,
    run_tool,
)

BUILDER = "libs-build"
Builder = Callable[[CacheKey, Path], None]
_DIGEST_RE = re.compile(r"[0-9a-f]{64}")


def builder_digest(program: str) -> str:
    """Ask the generator for the digest of its scripts.

    Parameters
    ----------
    program : str
        The generator, by name or absolute path.

    Returns
    -------
    str
        The first 16 hexadecimal digits of what `--digest` prints; empty
        when the generator is not found or is one without `--digest`.
    """
    if shutil.which(program) is None:
        return ""
    done = run_tool(
        [program, "--digest"],
        capture_output=True,
        text=True,
        check=False,
        allowed=allow_only(program),
        timeout=60,
    )
    text = str(done.stdout).strip()
    if done.returncode or not _DIGEST_RE.fullmatch(text):
        return ""
    return text[:16]


def run_builder(
    program: str = BUILDER, pthread: Path | None = None
) -> Builder:
    """Make the function that runs the generator of the image.

    Parameters
    ----------
    program : str, optional
        The generator, by name or absolute path.
    pthread : Path, optional
        The folder of the `pthread.h`, for a key with threads.

    Returns
    -------
    Callable
        A function that takes the key and the output folder and runs
        `libs-build --march --mabi --width --out` and, for a key with
        threads, `--threads` with `LIBS_PTHREAD_INCLUDE`.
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
        model: list[str] = []
        env = None
        if key.threads != "single":
            model = ["--threads", key.threads]
            env = clean_environment()
            env["LIBS_PTHREAD_INCLUDE"] = str(pthread)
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
                *model,
            ],
            env=env,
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


def ensure(
    cache: Cache, name: str, check: Check, build: Callable[[Path], None]
) -> Path:
    """Give the folder of a key, generating it when it is not cached.

    Two processes that ask for the same key at the same time generate
    it once: the second waits for the lock and then finds the folder.

    Parameters
    ----------
    cache : Cache
        The cache.
    name : str
        The folder name of the key.
    check : Check
        Gives the problems of a folder that should be of the key.
    build : Callable
        Generates the libraries of the key into a folder.

    Returns
    -------
    Path
        The folder of the key.
    """
    found = cache.lookup(name, check)
    if found is not None:
        return found
    with cache.locked(name):
        found = cache.lookup(name, check)
        if found is not None:
            return found
        print(
            f"generating {name} (a few minutes the first time)",
            file=sys.stderr,
        )
        scratch = cache.scratch()
        try:
            build(scratch)
            return cache.publish(name, scratch, check)
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
