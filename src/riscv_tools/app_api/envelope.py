"""O envelope dos documentos JSON e os erros que eles relatam."""

import json
import os
import subprocess
import sys
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, NoReturn

import ruamel.yaml
import yaml

from riscv_tools import __version__

SCHEMA_VERSION = 1


@dataclass(frozen=True)
class Problem:
    """Um achado sobre uma plataforma ou um pedido.

    Parameters
    ----------
    severity : str
        `error`, `warning` ou `note`.
    message : str
        O que está errado.
    code : str
        O código da regra, ou `check`.
    path : tuple of (str or int), optional
        Onde no documento da plataforma. Vazio quando não se sabe.
    """

    severity: str
    message: str
    code: str = "check"
    path: tuple[str | int, ...] = ()

    def as_json(self) -> dict[str, Any]:
        """Escreve o problema como o contrato pede."""
        return {
            "severity": self.severity,
            "code": self.code,
            "message": self.message,
            "path": list(self.path) or None,
        }


class ApiError(Exception):
    """Uma falha que o app fica sabendo.

    Parameters
    ----------
    code : str
        Um dos códigos do contrato.
    message : str
        O que falhou.
    problems : sequence of Problem, optional
        Os achados por trás da falha.
    data : dict of {str: Any}, optional
        O que foi feito antes da falha.
    """

    def __init__(
        self,
        code: str,
        message: str,
        problems: Sequence[Problem] = (),
        data: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.problems = tuple(problems)
        self.data = data


@dataclass(frozen=True)
class Reply:
    """O que um comando responde quando dá certo.

    Parameters
    ----------
    data : dict of {str: Any}
        O resultado.
    problems : tuple of Problem
        Achados que não param o comando.
    """

    data: dict[str, Any]
    problems: tuple[Problem, ...] = field(default=())


def document(
    command: str,
    data: dict[str, Any] | None,
    problems: Sequence[Problem],
    error: ApiError | None = None,
) -> dict[str, Any]:
    """Monta o envelope de uma resposta ou de uma falha.

    Parameters
    ----------
    command : str
        Nome do comando, como `platform.show`.
    data : dict of {str: Any} or None
        O resultado.
    problems : sequence of Problem
        Os achados.
    error : ApiError, optional
        A falha, ou None em caso de sucesso.

    Returns
    -------
    dict of {str: Any}
        O documento.
    """
    found: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "command": command,
        "tools_version": __version__,
        "ok": error is None,
        "data": data,
        "problems": [problem.as_json() for problem in problems],
    }
    if error is not None:
        found["error"] = {"code": error.code, "message": str(error)}
    return found


@contextmanager
def _output_to_stderr() -> Generator[None]:
    """Manda para o stderr o que as etapas imprimem, filhos inclusive."""
    sys.stdout.flush()
    saved = os.dup(1)
    os.dup2(2, 1)
    try:
        yield
    finally:
        sys.stdout.flush()
        os.dup2(saved, 1)
        os.close(saved)


def _failure(error: Exception) -> ApiError:
    """Transforma uma falha imprevista de etapa numa do contrato."""
    if isinstance(error, ApiError):
        return error
    if isinstance(error, subprocess.CalledProcessError):
        return ApiError("git_failed", str(error))
    if isinstance(error, FileExistsError):
        return ApiError("exists", str(error))
    if isinstance(error, FileNotFoundError):
        return ApiError("not_found", str(error))
    return ApiError("invalid_request", str(error))


def run(command: str, action: Callable[[], Reply]) -> NoReturn:
    """Roda um comando, imprime o documento dele e sai.

    Parameters
    ----------
    command : str
        Nome do comando.
    action : Callable
        Faz o trabalho e dá a resposta.
    """
    try:
        with _output_to_stderr():
            reply = action()
    except (
        ApiError,
        ValueError,
        OSError,
        RuntimeError,
        subprocess.CalledProcessError,
        yaml.YAMLError,
        ruamel.yaml.YAMLError,
    ) as error:
        failure = _failure(error)
        found = document(command, failure.data, failure.problems, failure)
        status = 1
    else:
        found = document(command, reply.data, reply.problems)
        status = 0
    print(json.dumps(found, indent=2, ensure_ascii=False))
    sys.exit(status)
