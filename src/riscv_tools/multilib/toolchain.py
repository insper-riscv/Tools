"""Ask the GCC and the `readelf` of a toolchain about a request."""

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
    """The GCC does not accept a `-march` and `-mabi` pair."""


def in_folder(path: Path, folder: str) -> bool:
    """Tell whether a file sits in the library folder of a variant.

    Parameters
    ----------
    path : Path
        The file.
    folder : str
        What `-print-multi-directory` printed.

    Returns
    -------
    bool
        True for the default variant (`.` or empty), and when the last
        parts of the folder of the file are `folder`.
    """
    if folder in ("", "."):
        return True
    return path.parent.as_posix().endswith(f"/{folder}")


def _flags(line: str) -> dict[str, str]:
    """Read the `@name=value` options of a `-print-multi-lib` line.

    Parameters
    ----------
    line : str
        `folder;@march=...@mabi=...`, with the options in any order.

    Returns
    -------
    dict of str to str
        The value of each option that has one.
    """
    options = line.partition(";")[2].split("@")
    return dict(o.split("=", 1) for o in options if "=" in o)


def readelf_of(gcc: str) -> str:
    """Name the `readelf` that goes with a GCC driver.

    Parameters
    ----------
    gcc : str
        The driver, such as `riscv32-unknown-elf-gcc`.

    Returns
    -------
    str
        The same name with `readelf` in place of the final `gcc`.

    Raises
    ------
    ValueError
        The name does not end in `gcc`.
    """
    if not gcc.endswith("gcc"):
        raise ValueError(f"cannot derive readelf from {gcc!r}: use --readelf")
    return gcc.removesuffix("gcc") + "readelf"


def _variant(march: str | None, abi: str | None) -> list[str]:
    """Write the options of a variant; none for the default one.

    Parameters
    ----------
    march : str or None
        The `-march` value.
    abi : str or None
        The `-mabi` value.

    Returns
    -------
    list of str
        The options.
    """
    found = [] if march is None else [f"-march={march}"]
    return found if abi is None else [*found, f"-mabi={abi}"]


def _first_error(text: str) -> str:
    """Keep the first line of a compiler message that says `error`.

    Parameters
    ----------
    text : str
        What the compiler wrote to standard error.

    Returns
    -------
    str
        That line, or the first one when none says `error`.
    """
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    errors = [line for line in lines if "error" in line]
    return (errors or lines or ["no message"])[0]


@dataclass
class Toolchain:
    """A GCC and its `readelf`, with the files already read kept.

    Parameters
    ----------
    gcc : str
        The driver.
    readelf : str
        The `readelf` of the same toolchain.
    """

    gcc: str
    readelf: str
    _files: dict[Path, list[ObjectInfo]] = field(
        default_factory=dict[Path, list[ObjectInfo]], repr=False
    )

    def _gcc(self, args: list[str]) -> tuple[int, str, str]:
        """Run the driver.

        Parameters
        ----------
        args : list of str
            The arguments.

        Returns
        -------
        tuple of (int, str, str)
            The exit status, standard output and standard error.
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
        """Ask the driver a `-print-*` question about a variant.

        Parameters
        ----------
        march : str
            The `-march` value.
        abi : str
            The `-mabi` value.
        query : str
            The option that asks.

        Returns
        -------
        str
            What the driver prints, stripped.

        Raises
        ------
        RefusedError
            The driver fails.
        """
        status, out, err = self._gcc(
            [*_variant(march, abi), f"--specs={SPECS}", query]
        )
        if status:
            raise RefusedError(_first_error(err))
        return out.strip()

    def version(self) -> str:
        """Read the version of the driver.

        Returns
        -------
        str
            What `-dumpfullversion` prints.
        """
        return self._gcc(["-dumpfullversion"])[1].strip()

    def probe(
        self, march: str | None = None, abi: str | None = None
    ) -> ObjectInfo:
        """Compile an empty object and read what the GCC records in it.

        Parameters
        ----------
        march : str, optional
            The `-march` value; None for the default of the compiler.
        abi : str, optional
            The `-mabi` value; None for the default of the compiler.

        Returns
        -------
        ObjectInfo
            The object, whose architecture is the `-march` expanded by
            the compiler itself, implied extensions included.

        Raises
        ------
        RefusedError
            The compiler does not accept the pair.
        ValueError
            The object records no architecture.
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
        """Read the library folder that the GCC picks for a variant.

        Parameters
        ----------
        march : str
            The `-march` value.
        abi : str
            The `-mabi` value.

        Returns
        -------
        str
            What `-print-multi-directory` prints; `.` for the default.
        """
        return self._ask(march, abi, "-print-multi-directory")

    def variants(self, march: str, abi: str) -> list[tuple[Arch, str]]:
        """List the library variants the toolchain was built with.

        Parameters
        ----------
        march : str
            A `-march` value the compiler accepts.
        abi : str
            The `-mabi` value.

        Returns
        -------
        list of tuple of (Arch, str)
            The architecture and the ABI of each variant, the default
            one not included.
        """
        listed = self._ask(march, abi, "-print-multi-lib")
        flags = (_flags(line) for line in listed.splitlines())
        return [
            (parse_arch(found["march"]), found["mabi"])
            for found in flags
            if "march" in found and "mabi" in found
        ]

    def library(self, march: str, abi: str, name: str) -> Path | None:
        """Find the file the driver links for a library name.

        Parameters
        ----------
        march : str
            The `-march` value.
        abi : str
            The `-mabi` value.
        name : str
            The file name, such as `libc.a`.

        Returns
        -------
        Path or None
            The file, or None when the driver does not find it.
        """
        found = self._ask(march, abi, f"-print-file-name={name}")
        path = Path(found)
        return path.resolve() if path.is_file() else None

    def _read(self, path: Path) -> list[ObjectInfo]:
        """Run `readelf -h -A` on a file.

        Parameters
        ----------
        path : Path
            An object or an archive.

        Returns
        -------
        list of ObjectInfo
            The objects found.

        Raises
        ------
        ValueError
            `readelf` fails.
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
        """Read a library, once per file.

        Parameters
        ----------
        path : Path
            The library.

        Returns
        -------
        list of ObjectInfo
            The objects of the file.
        """
        if path not in self._files:
            self._files[path] = self._read(path)
        return self._files[path]
