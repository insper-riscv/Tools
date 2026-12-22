"""O único lugar que inicia um subprocesso.

O pacote roda programas da toolchain (GHDL, GCC, Spike, Quartus, git e
outros) com listas de argumentos que ele mesmo monta. Cada uma dessas
execuções passa por `Tool`, que dá estas garantias.

- O programa chega pelo nome, que precisa casar com a lista de nomes que
  o chamador permite (`KNOWN_TOOLS` por padrão). Ele é resolvido para um
  caminho absoluto com `shutil.which`, de modo que o `PATH` é lido uma
  vez e o programa que roda é o que foi conferido.
- São recusados com `ToolRefusedError` um caminho relativo, um caminho
  com `..`, um nome vazio, um nome fora da lista e um programa que não
  existe.
- Nenhum shell lê os argumentos. Eles são `str` ou `Path`, e um NUL ou
  um argumento vazio é recusado (a menos que `allow_empty` diga o
  contrário).
- Argumentos que vêm de uma configuração ou de fora vão em `external`, e
  um que comece com `-` é recusado, ou é posto depois de um `--` quando
  `dashdash` está ligado.
- O timeout tem de ser informado (`NO_LIMIT` diz isso de propósito).
- O programa resolvido fica numa pasta confiável (as do sistema, a do
  Python em uso, as do `PATH` e as de `RISCV_TOOLS_TRUSTED_DIRS`); um
  caminho absoluto fora delas é recusado mesmo com o nome permitido.
- O ambiente é só o que os programas da toolchain precisam (lista de
  permissão), sem o que parece um segredo, e `env=` o substitui por
  inteiro.
"""

import fnmatch
import glob
import logging
import os
import shutil
import subprocess
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

NO_LIMIT: float | None = None
QUICK: float = 120.0

KNOWN_TOOLS: tuple[str, ...] = (
    "ghdl",
    "sby",
    "yosys",
    "spike",
    "clang*",
    "git",
    "tee",
    "sh",
    "bash",
    "make",
    "tclsh",
    "docker",
    "lsusb",
    "udevadm",
    "jtagconfig",
    "quartus_*",
    "nios2-*",
    "shfmt",
    "shellcheck",
    "hadolint",
    "dart",
    "uv",
    "uvx",
    "ruff",
    "pyright",
    "pyrefly",
    "pylint",
    "pycodestyle",
    "pydocstyle",
    "complexipy",
    "semgrep",
    "radon",
    "typos",
    "isort",
    "deptry",
    "codeclone",
    "vsg",
    "cargo",
    "rustfmt",
    "riscv-tools",
    "python*",
    "gcc",
    "g++",
    "nm",
    "objcopy",
    "objdump",
    "size",
    "riscv*-*",
)
TRUSTED_DIRS_VAR = "RISCV_TOOLS_TRUSTED_DIRS"
_SYSTEM_DIRS = ("/usr", "/bin", "/sbin", "/opt", "/snap")
_SENSITIVE = (
    "*TOKEN*",
    "*SECRET*",
    "*PASSWORD*",
    "*PASSWD*",
    "*KEY*",
    "*CREDENTIAL*",
    "*AUTH*",
    "NETRC",
    "GH_*",
    "SSH_*",
)
# O que os filhos precisam: a sessão, o idioma, o terminal, o display
# (Quartus), o Docker (sem DOCKER_AUTH_CONFIG, que `_SENSITIVE` barra),
# as toolchains (Quartus, RISC-V, Rust, uv, GHDL) e o proxy.
_ALLOWED_ENV = (
    "PATH",
    "HOME",
    "USER",
    "LOGNAME",
    "SHELL",
    "PWD",
    "TERM",
    "COLORTERM",
    "NO_COLOR",
    "FORCE_COLOR",
    "COLUMNS",
    "LINES",
    "CI",
    "TZ",
    "LANG",
    "LANGUAGE",
    "LC_*",
    "TMPDIR",
    "TEMP",
    "TMP",
    "DISPLAY",
    "XAUTHORITY",
    "WAYLAND_DISPLAY",
    "XDG_*",
    "DBUS_SESSION_BUS_ADDRESS",
    "LD_LIBRARY_PATH",
    "LM_LICENSE_FILE",
    "DOCKER_HOST",
    "DOCKER_CONTEXT",
    "DOCKER_CONFIG",
    "DOCKER_BUILDKIT",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "NO_PROXY",
    "SSL_CERT_*",
    "REQUESTS_CA_BUNDLE",
    "QUARTUS_*",
    "ALTERA*",
    "RISCV_*",
    "GHDL*",
    "SPIKE*",
    "LIBS_*",
    "CARGO_HOME",
    "RUSTUP_HOME",
    "RUSTUP_TOOLCHAIN",
    "UV_*",
    "VIRTUAL_ENV",
    "PYTHON*",
    "CC",
    "CXX",
    "GIT_TERMINAL_PROMPT",
)


LOG = logging.getLogger(__name__)


class ToolRefusedError(ValueError):
    """O programa ou um argumento quebrou uma garantia de `Tool`."""


class ToolTimeoutError(RuntimeError):
    """O programa passou do timeout e foi encerrado à força."""


@dataclass(frozen=True)
class External:
    """Argumentos que vêm de uma configuração ou de fora.

    Attributes
    ----------
    values : tuple of str or Path
        Os argumentos; vão por último na linha de comando.
    dashdash : bool
        Põe `--` antes deles, o que permite que comecem com `-`. Sem
        isso, um que comece com `-` é recusado.
    """

    values: tuple[str | Path, ...] = ()
    dashdash: bool = False


def _matches(name: str, patterns: Iterable[str]) -> bool:
    """Diz se o nome de uma variável casa com algum padrão.

    Parameters
    ----------
    name : str
        O nome da variável.
    patterns : iterable of str
        Os padrões `fnmatch`, em maiúsculas ou minúsculas.

    Returns
    -------
    bool
        True quando algum padrão casa, sem diferenciar maiúsculas.
    """
    upper = name.upper()
    return any(fnmatch.fnmatch(upper, p.upper()) for p in patterns)


def clean_environment(
    base: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Devolve o ambiente que os programas da toolchain precisam.

    Parameters
    ----------
    base : mapping of str to str, optional
        O ambiente a limpar; por padrão, o do processo.

    Returns
    -------
    dict of str to str
        As variáveis cujo nome está na lista de permissão e não casa
        com nenhum padrão de segredo.
    """
    source = os.environ if base is None else base
    return {
        name: value
        for name, value in source.items()
        if _matches(name, _ALLOWED_ENV) and not _matches(name, _SENSITIVE)
    }


def trusted_directories() -> tuple[str, ...]:
    """Lista as pastas onde um programa pode ficar.

    Returns
    -------
    tuple of str
        As pastas do sistema, as do Python em uso, as de `~/.local/bin`
        e `~/.cargo/bin`, as entradas absolutas do `PATH` e as de
        `RISCV_TOOLS_TRUSTED_DIRS`.
    """
    home = Path.home()
    found = [
        *_SYSTEM_DIRS,
        sys.prefix,
        sys.base_prefix,
        str(home / ".local" / "bin"),
        str(home / ".cargo" / "bin"),
    ]
    for var in (
        os.environ.get("PATH", ""),
        os.environ.get(TRUSTED_DIRS_VAR, ""),
    ):
        found += [p for p in var.split(os.pathsep) if p.startswith("/")]
    return tuple(os.path.normpath(p) for p in found)


def _is_trusted(program: str) -> bool:
    """Diz se o programa fica numa pasta confiável.

    Parameters
    ----------
    program : str
        O caminho resolvido.

    Returns
    -------
    bool
        True quando é absoluto e está sob uma pasta de
        `trusted_directories`.
    """
    if not program.startswith("/"):
        return False
    path = Path(os.path.normpath(program))
    return any(path.is_relative_to(root) for root in trusted_directories())


def _text(item: object, allow_empty: bool) -> str:
    """Confere um argumento e o devolve como texto.

    Parameters
    ----------
    item : object
        O argumento.
    allow_empty : bool
        Aceita um vazio.

    Returns
    -------
    str
        O argumento como texto.

    Raises
    ------
    ToolRefusedError
        Não é `str` nem `Path`, tem um NUL ou está vazio.
    """
    if not isinstance(item, (str, Path)):
        raise ToolRefusedError(f"{item!r} is neither str nor Path")
    value = str(item)
    if "\0" in value:
        raise ToolRefusedError("an argument has a NUL")
    if not value and not allow_empty:
        raise ToolRefusedError("an argument is empty")
    return value


def _refuse_shell(options: Mapping[str, Any]) -> None:
    """Recusa as opções que deixariam um shell ler o comando.

    Parameters
    ----------
    options : mapping of str to Any
        As opções para o `subprocess`.

    Raises
    ------
    ToolRefusedError
        `shell` é verdadeiro ou `executable` foi informado.
    """
    if options.get("shell") or "executable" in options:
        raise ToolRefusedError("no shell and no other executable")


class Tool:
    """Um programa que pode ser rodado, resolvido e conferido uma vez.

    Parameters
    ----------
    name : str or Path
        O nome do programa, ou o caminho absoluto dele, numa pasta de
        `trusted_directories`.
    allowed : iterable of str, optional
        Os padrões de nome que o chamador permite (`fnmatch`); por
        padrão, `KNOWN_TOOLS`.
    allow_empty : bool, optional
        Aceita um argumento vazio.

    Raises
    ------
    ToolRefusedError
        O nome está vazio, é relativo, está fora da lista ou não foi
        encontrado.
    """

    def __init__(
        self,
        name: str | Path,
        allowed: Iterable[str] = KNOWN_TOOLS,
        allow_empty: bool = False,
    ) -> None:
        self.path = self._resolve(str(name), tuple(allowed))
        self.allow_empty = allow_empty

    @staticmethod
    def _resolve(name: str, allowed: tuple[str, ...]) -> str:
        """Confere um nome e o transforma em um caminho absoluto.

        Parameters
        ----------
        name : str
            O nome ou o caminho absoluto do programa.
        allowed : tuple of str
            Os padrões de nome permitidos.

        Returns
        -------
        str
            O caminho absoluto do programa.

        Raises
        ------
        ToolRefusedError
            O nome quebra uma das regras.
        """
        if not name or "\0" in name:
            raise ToolRefusedError("the program has no usable name")
        base = Path(name).name
        if not any(fnmatch.fnmatch(base, pattern) for pattern in allowed):
            raise ToolRefusedError(f"{base} is not an allowed program")
        if "/" in name and not name.startswith("/"):
            raise ToolRefusedError(f"{name} is a relative path")
        if ".." in Path(name).parts:
            raise ToolRefusedError(f"{name} has a '..' part")
        found = shutil.which(name)
        if found is None:
            raise ToolRefusedError(f"{name} was not found")
        if not _is_trusted(found):
            raise ToolRefusedError(f"{found} is not in a trusted directory")
        return found

    def _argv(
        self, args: Sequence[object], external: External | None
    ) -> list[str]:
        """Confere os argumentos e põe o comando inteiro em ordem.

        Parameters
        ----------
        args : sequence of object
            Os argumentos que o código escreveu.
        external : External or None
            Os argumentos que vêm de fora do código.

        Returns
        -------
        list of str
            O programa e seus argumentos.

        Raises
        ------
        ToolRefusedError
            Um argumento é recusado.
        """
        argv = [self.path, *(_text(a, self.allow_empty) for a in args)]
        if external is None or not external.values:
            return argv
        outside = [_text(a, self.allow_empty) for a in external.values]
        if external.dashdash:
            return [*argv, "--", *outside]
        if any(item.startswith("-") for item in outside):
            raise ToolRefusedError("an external argument starts with '-'")
        return [*argv, *outside]

    def run(
        self,
        args: Sequence[str | Path],
        *,
        timeout: float | None,
        external: External | None = None,
        env: Mapping[str, str] | None = None,
        **options: Any,
    ) -> subprocess.CompletedProcess[Any]:
        """Roda o programa até o fim.

        Parameters
        ----------
        args : sequence of str or Path
            Os argumentos que o código escreveu.
        timeout : float or None
            Segundos antes de o programa ser encerrado; `NO_LIMIT` para
            não haver limite.
        external : External, optional
            Argumentos vindos de uma configuração ou de fora.
        env : mapping of str to str, optional
            O ambiente inteiro; por padrão, o do processo já limpo.
        **options : Any
            As outras opções de `subprocess.run` (`cwd`, `input`,
            `check`, `capture_output`, `text`, `stdout`...).

        Returns
        -------
        subprocess.CompletedProcess
            O resultado.

        Raises
        ------
        ToolRefusedError
            Um argumento, ou uma opção como `shell`, é recusado.
        ToolTimeoutError
            O programa passou do timeout.
        """
        argv = self._argv(args, external)
        _refuse_shell(options)
        check = bool(options.pop("check", False))
        environment = clean_environment() if env is None else dict(env)
        LOG.debug("run %s", " ".join(argv))
        done: subprocess.CompletedProcess[Any]
        try:
            done = cast(
                "subprocess.CompletedProcess[Any]",
                subprocess.run(
                    argv,
                    timeout=timeout,
                    check=check,
                    env=environment,
                    **options,
                ),
            )
        except subprocess.TimeoutExpired as error:
            raise ToolTimeoutError(
                f"{argv[0]} ran past {timeout} s"
            ) from error
        return done

    def popen(
        self,
        args: Sequence[str | Path],
        *,
        external: External | None = None,
        env: Mapping[str, str] | None = None,
        **options: Any,
    ) -> subprocess.Popen[Any]:
        """Inicia o programa e o deixa rodando.

        Parameters
        ----------
        args : sequence of str or Path
            Os argumentos que o código escreveu.
        external : External, optional
            Argumentos vindos de uma configuração ou de fora.
        env : mapping of str to str, optional
            O ambiente inteiro; por padrão, o já limpo.
        **options : Any
            As outras opções de `subprocess.Popen`.

        Returns
        -------
        subprocess.Popen
            O processo iniciado.

        Raises
        ------
        ToolRefusedError
            Um argumento, ou uma opção como `shell`, é recusado.
        """
        argv = self._argv(args, external)
        _refuse_shell(options)
        environment = clean_environment() if env is None else dict(env)
        return subprocess.Popen(argv, env=environment, **options)


def run_tool(
    argv: Sequence[str | Path],
    *,
    timeout: float | None,
    allowed: Iterable[str] = KNOWN_TOOLS,
    **options: Any,
) -> subprocess.CompletedProcess[Any]:
    """Roda um comando cujo primeiro item é o programa.

    Parameters
    ----------
    argv : sequence of str or Path
        O programa e seus argumentos.
    timeout : float or None
        Segundos antes de ele ser encerrado; `NO_LIMIT` para não haver
        limite.
    allowed : iterable of str, optional
        Os padrões de nome permitidos para o programa.
    **options : Any
        As opções de `Tool.run`.

    Returns
    -------
    subprocess.CompletedProcess
        O resultado.

    Raises
    ------
    ToolRefusedError
        O comando está vazio ou quebra uma garantia.
    """
    if not argv:
        raise ToolRefusedError("the command is empty")
    return Tool(argv[0], allowed).run(argv[1:], timeout=timeout, **options)


def start_tool(
    argv: Sequence[str | Path],
    *,
    allowed: Iterable[str] = KNOWN_TOOLS,
    **options: Any,
) -> subprocess.Popen[Any]:
    """Inicia um comando cujo primeiro item é o programa.

    Parameters
    ----------
    argv : sequence of str or Path
        O programa e seus argumentos.
    allowed : iterable of str, optional
        Os padrões de nome permitidos para o programa.
    **options : Any
        As opções de `Tool.popen`.

    Returns
    -------
    subprocess.Popen
        O processo iniciado.

    Raises
    ------
    ToolRefusedError
        O comando está vazio ou quebra uma garantia.
    """
    if not argv:
        raise ToolRefusedError("the command is empty")
    return Tool(argv[0], allowed).popen(argv[1:], **options)


def allow_only(program: str | Path) -> tuple[str, ...]:
    """Permite só o programa que a configuração ou a pessoa escolheu.

    Parameters
    ----------
    program : str or Path
        O programa, pelo nome ou pelo caminho absoluto.

    Returns
    -------
    tuple of str
        O nome-base dele com os caracteres de glob escapados, para o
        argumento `allowed`.
    """
    return (glob.escape(Path(program).name),)
