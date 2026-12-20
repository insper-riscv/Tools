"""Consulta o GCC e o `readelf` de uma toolchain sobre um pedido."""

import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from riscv_tools.multilib.arch import Arch, parse_arch
from riscv_tools.multilib.objects import ObjectInfo, parse_readelf
from riscv_tools.process import QUICK, allow_only, run_tool

GCC = "riscv32-unknown-elf-gcc"
SPECS = "picolibc.specs"
_PROBE = "int riscv_tools_probe;\n"


class RefusedError(ValueError):
    """O GCC não aceita um par de `-march` e `-mabi`."""


def in_folder(path: Path, folder: str) -> bool:
    """Diz se um arquivo está na pasta de bibliotecas de uma variante.

    Parameters
    ----------
    path : Path
        O arquivo.
    folder : str
        O que `-print-multi-directory` imprimiu.

    Returns
    -------
    bool
        True para a variante padrão (`.` ou vazio), e quando as últimas
        partes da pasta do arquivo são `folder`.
    """
    if folder in ("", "."):
        return True
    return path.parent.as_posix().endswith(f"/{folder}")


def _flags(line: str) -> dict[str, str]:
    """Lê as opções `@nome=valor` de uma linha de `-print-multi-lib`.

    Parameters
    ----------
    line : str
        `folder;@march=...@mabi=...`, com as opções em qualquer ordem.

    Returns
    -------
    dict of str to str
        O valor de cada opção que tem um.
    """
    options = line.partition(";")[2].split("@")
    return dict(o.split("=", 1) for o in options if "=" in o)


def readelf_of(gcc: str) -> str:
    """Nomeia o `readelf` que acompanha um driver do GCC.

    Parameters
    ----------
    gcc : str
        O driver, como `riscv32-unknown-elf-gcc`.

    Returns
    -------
    str
        O mesmo nome com `readelf` no lugar do `gcc` final.

    Raises
    ------
    ValueError
        O nome não termina em `gcc`.
    """
    if not gcc.endswith("gcc"):
        raise ValueError(f"cannot derive readelf from {gcc!r}: use --readelf")
    return gcc.removesuffix("gcc") + "readelf"


def _variant(march: str | None, abi: str | None) -> list[str]:
    """Escreve as opções de uma variante, nenhuma para a padrão.

    Parameters
    ----------
    march : str or None
        O valor de `-march`.
    abi : str or None
        O valor de `-mabi`.

    Returns
    -------
    list of str
        As opções.
    """
    found = [] if march is None else [f"-march={march}"]
    return found if abi is None else [*found, f"-mabi={abi}"]


def _first_error(text: str) -> str:
    """Guarda a primeira linha com `error` de uma mensagem do GCC.

    Parameters
    ----------
    text : str
        O que o compilador escreveu na saída de erro.

    Returns
    -------
    str
        Essa linha, ou a primeira quando nenhuma diz `error`.
    """
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    errors = [line for line in lines if "error" in line]
    return (errors or lines or ["no message"])[0]


@dataclass
class Toolchain:
    """Um GCC e o `readelf` dele, guardando os arquivos já lidos.

    Parameters
    ----------
    gcc : str
        O driver.
    readelf : str
        O `readelf` da mesma toolchain.
    """

    gcc: str
    readelf: str
    _files: dict[Path, list[ObjectInfo]] = field(
        default_factory=dict[Path, list[ObjectInfo]], repr=False
    )

    def _gcc(self, args: list[str]) -> tuple[int, str, str]:
        """Roda o driver.

        Parameters
        ----------
        args : list of str
            Os argumentos.

        Returns
        -------
        tuple of (int, str, str)
            O status de saída, a saída padrão e a saída de erro.
        """
        done = run_tool(
            [self.gcc, *args],
            check=False,
            capture_output=True,
            text=True,
            allowed=allow_only(self.gcc),
            timeout=QUICK,
        )
        return done.returncode, done.stdout, done.stderr

    def _ask(self, march: str, abi: str, query: str) -> str:
        """Faz ao driver uma pergunta `-print-*` sobre uma variante.

        Parameters
        ----------
        march : str
            O valor de `-march`.
        abi : str
            O valor de `-mabi`.
        query : str
            A opção que faz a pergunta.

        Returns
        -------
        str
            O que o driver imprime, sem espaços nas pontas.

        Raises
        ------
        RefusedError
            O driver falha.
        """
        status, out, err = self._gcc(
            [*_variant(march, abi), f"--specs={SPECS}", query]
        )
        if status:
            raise RefusedError(_first_error(err))
        return out.strip()

    def version(self) -> str:
        """Lê a versão do driver.

        Returns
        -------
        str
            O que `-dumpfullversion` imprime.
        """
        return self._gcc(["-dumpfullversion"])[1].strip()

    def probe(
        self, march: str | None = None, abi: str | None = None
    ) -> ObjectInfo:
        """Compila um objeto vazio e lê o que o GCC registra nele.

        Parameters
        ----------
        march : str, optional
            O valor de `-march`. None para o padrão do compilador.
        abi : str, optional
            O valor de `-mabi`. None para o padrão do compilador.

        Returns
        -------
        ObjectInfo
            O objeto, cuja arquitetura é o `-march` expandido pelo
            próprio compilador, com as extensões implícitas.

        Raises
        ------
        RefusedError
            O compilador não aceita o par.
        ValueError
            O objeto não registra arquitetura.
        """
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "probe.c"
            target = Path(folder) / "probe.o"
            source.write_text(_PROBE, encoding="utf-8")
            status, _, err = self._gcc(
                [
                    *_variant(march, abi),
                    "-c",
                    str(source),
                    "-o",
                    str(target),
                ]
            )
            if status:
                raise RefusedError(_first_error(err))
            found = self._read(target)
        if not found or found[0].arch is None:
            raise ValueError(
                f"{self.gcc} records no architecture in its objects"
            )
        return found[0]

    def multidir(self, march: str, abi: str) -> str:
        """Lê a pasta de bibliotecas do GCC para uma variante.

        Parameters
        ----------
        march : str
            O valor de `-march`.
        abi : str
            O valor de `-mabi`.

        Returns
        -------
        str
            O que `-print-multi-directory` imprime, `.` para a padrão.
        """
        return self._ask(march, abi, "-print-multi-directory")

    def variants(self, march: str, abi: str) -> list[tuple[Arch, str]]:
        """Lista as variantes de biblioteca geradas com a toolchain.

        Parameters
        ----------
        march : str
            Um valor de `-march` que o compilador aceita.
        abi : str
            O valor de `-mabi`.

        Returns
        -------
        list of tuple of (Arch, str)
            A arquitetura e a ABI de cada variante, sem incluir a
            padrão.
        """
        listed = self._ask(march, abi, "-print-multi-lib")
        flags = (_flags(line) for line in listed.splitlines())
        return [
            (parse_arch(found["march"]), found["mabi"])
            for found in flags
            if "march" in found and "mabi" in found
        ]

    def library(self, march: str, abi: str, name: str) -> Path | None:
        """Acha o arquivo que o driver liga para um nome de biblioteca.

        Parameters
        ----------
        march : str
            O valor de `-march`.
        abi : str
            O valor de `-mabi`.
        name : str
            O nome do arquivo, como `libc.a`.

        Returns
        -------
        Path or None
            O arquivo, ou None quando o driver não o acha.
        """
        found = self._ask(march, abi, f"-print-file-name={name}")
        path = Path(found)
        return path.resolve() if path.is_file() else None

    def _read(self, path: Path) -> list[ObjectInfo]:
        """Roda `readelf -h -A` num arquivo.

        Parameters
        ----------
        path : Path
            Um objeto ou um arquivo `.a`.

        Returns
        -------
        list of ObjectInfo
            Os objetos achados.

        Raises
        ------
        ValueError
            O `readelf` falha.
        """
        done = run_tool(
            [self.readelf, "-h", "-A", path],
            check=False,
            capture_output=True,
            text=True,
            errors="replace",
            allowed=allow_only(self.readelf),
            timeout=QUICK,
        )
        if done.returncode:
            raise ValueError(f"{path}: {_first_error(done.stderr)}")
        return parse_readelf(done.stdout, path.name)

    def objects(self, path: Path) -> list[ObjectInfo]:
        """Lê uma biblioteca, uma vez por arquivo.

        Parameters
        ----------
        path : Path
            A biblioteca.

        Returns
        -------
        list of ObjectInfo
            Os objetos do arquivo.
        """
        if path not in self._files:
            self._files[path] = self._read(path)
        return self._files[path]
