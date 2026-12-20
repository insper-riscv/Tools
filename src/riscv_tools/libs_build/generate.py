"""Gera com um gerador as bibliotecas de uma chave, uma só vez."""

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
    """Pede ao gerador o resumo dos scripts dele.

    Parameters
    ----------
    program : str
        O gerador, por nome ou caminho absoluto.

    Returns
    -------
    str
        Os 16 primeiros dígitos hexadecimais do que `--digest` imprime.
        Vazio quando o gerador não é achado ou não tem `--digest`.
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
    """Cria a função que roda o gerador da imagem.

    Parameters
    ----------
    program : str, optional
        O gerador, por nome ou caminho absoluto.
    pthread : Path, optional
        A pasta do `pthread.h`, para uma chave com threads.

    Returns
    -------
    Callable
        Uma função que recebe a chave e a pasta de saída e roda
        `libs-build --march --mabi --width --out` e, para uma chave com
        threads, `--threads` com `LIBS_PTHREAD_INCLUDE`.
    """

    def build(key: CacheKey, out: Path) -> None:
        """Roda o gerador para uma chave.

        Parameters
        ----------
        key : CacheKey
            A chave.
        out : Path
            A pasta que o `libs-build` escreve.

        Raises
        ------
        LibsBuildError
            O gerador sai com um status diferente de zero.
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
    """Dá a pasta de uma chave, gerando-a quando não está no cache.

    Dois processos que pedem a mesma chave ao mesmo tempo a geram uma só
    vez, pois o segundo espera a trava e então acha a pasta.

    Parameters
    ----------
    cache : Cache
        O cache.
    name : str
        O nome de pasta da chave.
    check : Check
        Dá os problemas de uma pasta que deveria ser da chave.
    build : Callable
        Gera numa pasta as bibliotecas da chave.

    Returns
    -------
    Path
        A pasta da chave.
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
