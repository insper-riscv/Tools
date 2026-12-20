"""GCC e `readelf` de mentira para os testes do `check-multilib`.

O `readelf` de mentira imprime o arquivo que recebe. Por isso um
"objeto" ou uma "biblioteca" destes testes é um arquivo de texto com a
saída que o `readelf -h -A` real escreveria para ele. O `gcc` de mentira
responde a partir de um arquivo JSON ao lado dele.
"""

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

LIBRARIES = (
    "libc.a",
    "libm.a",
    "libgcc.a",
    "crt0.o",
    "libstdc++.a",
    "libsupc++.a",
)
ROOT_ARCH = "rv32i2p1"

_FAKE_GCC = """
import json, pathlib, sys

here = pathlib.Path(__file__).parent
world = json.loads((here / "world.json").read_text())
args = sys.argv[1:]
options = dict(a[1:].split("=", 1) for a in args if a.startswith("-m"))
march = options.get("march", "rv32i")
abi = options.get("mabi", "ilp32")
key = march + "/" + abi
if args == ["-dumpfullversion"]:
    print("16.0.0")
    sys.exit(0)
if key not in world["requests"]:
    print("cc1: error: bad -march " + march, file=sys.stderr)
    sys.exit(1)
request = world["requests"][key]
folder = here / "lib" / request["folder"]
if "-c" in args:
    out = pathlib.Path(args[args.index("-o") + 1])
    out.write_text(request["object"])
elif "-print-multi-directory" in args:
    print(request["folder"])
elif "-print-multi-lib" in args:
    print(". ;")
    for name in world["variants"]:
        march_of, abi_of = name.split("/")
        print(name + ";@march=" + march_of + "@mabi=" + abi_of)
else:
    name = args[-1].split("=", 1)[1]
    path = folder / name
    print(path if path.is_file() else name)
"""


def member(
    arch: str | None,
    *,
    flags: int = 0,
    xlen: int = 32,
    name: str | None = None,
) -> str:
    """Escreve o que o `readelf -h -A` diz sobre um objeto.

    Parameters
    ----------
    arch : str or None
        O `Tag_RISCV_arch`. None para um objeto sem atributos.
    flags : int, optional
        O `e_flags` do cabeçalho.
    xlen : int, optional
        32 ou 64.
    name : str, optional
        O nome do membro, que o torna parte de um arquivo `.a`.

    Returns
    -------
    str
        O texto.
    """
    lines = [] if name is None else [f"File: /lib/x.a({name})"]
    lines += [
        "ELF Header:",
        f"  Class:                             ELF{xlen}",
        f"  Flags:                             {flags:#x}",
    ]
    if arch is not None:
        lines += [
            "Attribute Section: riscv",
            "File Attributes",
            f'  Tag_RISCV_arch: "{arch}"',
        ]
    return "\n".join(lines) + "\n"


@dataclass
class FakeToolchain:
    """As respostas do GCC de mentira, gravadas numa pasta.

    Parameters
    ----------
    root : Path
        A pasta.
    variants : list of str
        As pastas `march/abi` da lista de multilib.
    """

    root: Path
    variants: list[str] = field(default_factory=list[str])
    requests: dict[str, dict[str, str]] = field(
        default_factory=dict[str, dict[str, str]]
    )

    @property
    def gcc(self) -> str:
        """Caminho do driver de mentira.

        Returns
        -------
        str
            O caminho. O `readelf` fica ao lado dele.
        """
        return str(self.root / "fake-gcc")

    def install(self) -> None:
        """Grava os dois programas e a biblioteca padrão."""
        self.root.mkdir(parents=True, exist_ok=True)
        driver = self.root / "fake-gcc"
        driver.write_text(f"#!{sys.executable}\n{_FAKE_GCC}")
        driver.chmod(0o755)
        readelf = self.root / "fake-readelf"
        readelf.write_text('#!/bin/sh\ncat "$3"\n')
        readelf.chmod(0o755)
        self.request("rv32i", "ilp32", ROOT_ARCH, ".")
        self.libraries(".", ROOT_ARCH)

    def request(
        self,
        march: str,
        abi: str,
        expanded: str,
        folder: str,
        *,
        xlen: int = 32,
    ) -> None:
        """Faz o driver aceitar um par.

        Parameters
        ----------
        march : str
            O `-march`.
        abi : str
            O `-mabi`.
        expanded : str
            A arquitetura que o driver grava para ele.
        folder : str
            O que o `-print-multi-directory` responde.
        xlen : int, optional
            Largura do objeto de sondagem.
        """
        self.requests[f"{march}/{abi}"] = {
            "folder": folder,
            "object": member(expanded, xlen=xlen),
        }
        self._save()

    def libraries(
        self,
        folder: str,
        arch: str | None,
        *,
        flags: int = 0,
        names: tuple[str, ...] = LIBRARIES,
    ) -> None:
        """Grava os arquivos de biblioteca da pasta de uma variante.

        Parameters
        ----------
        folder : str
            A pasta dentro de `lib`.
        arch : str or None
            A arquitetura dos objetos.
        flags : int, optional
            O `e_flags` dos objetos.
        names : tuple of str, optional
            Os arquivos a gravar.
        """
        target = self.root / "lib" / folder
        target.mkdir(parents=True, exist_ok=True)
        for name in names:
            (target / name).write_text(member(arch, flags=flags, name="a.o"))

    def _save(self) -> None:
        """Grava as respostas do driver."""
        world: dict[str, Any] = {
            "variants": self.variants,
            "requests": self.requests,
        }
        (self.root / "world.json").write_text(json.dumps(world))
