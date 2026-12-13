"""A fake GCC and `readelf` for the tests of `check-multilib`.

The fake `readelf` prints the file it is given, so an "object" or a
"library" of these tests is a text file with the output that the real
`readelf -h -A` would write for it. The fake `gcc` answers from a JSON
file beside it.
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
    """Write what `readelf -h -A` says about one object.

    Parameters
    ----------
    arch : str or None
        The `Tag_RISCV_arch`; None for an object without attributes.
    flags : int, optional
        The `e_flags` of the header.
    xlen : int, optional
        32 or 64.
    name : str, optional
        The member name, which makes it part of an archive.

    Returns
    -------
    str
        The text.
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
    """The answers of the fake GCC, written to a folder.

    Parameters
    ----------
    root : Path
        The folder.
    variants : list of str
        The `march/abi` folders of the multilib list.
    """

    root: Path
    variants: list[str] = field(default_factory=list[str])
    requests: dict[str, dict[str, str]] = field(
        default_factory=dict[str, dict[str, str]]
    )

    @property
    def gcc(self) -> str:
        """Path of the fake driver.

        Returns
        -------
        str
            The path; `readelf` sits beside it.
        """
        return str(self.root / "fake-gcc")

    def install(self) -> None:
        """Write the two programs and the default library."""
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
        """Make the driver accept a pair.

        Parameters
        ----------
        march : str
            The `-march`.
        abi : str
            The `-mabi`.
        expanded : str
            The architecture the driver records for it.
        folder : str
            What `-print-multi-directory` answers.
        xlen : int, optional
            Width of the probe object.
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
        """Write the library files of a variant folder.

        Parameters
        ----------
        folder : str
            The folder under `lib`.
        arch : str or None
            The architecture of the objects.
        flags : int, optional
            The `e_flags` of the objects.
        names : tuple of str, optional
            The files to write.
        """
        target = self.root / "lib" / folder
        target.mkdir(parents=True, exist_ok=True)
        for name in names:
            (target / name).write_text(member(arch, flags=flags, name="a.o"))

    def _save(self) -> None:
        """Write the answers of the driver."""
        world: dict[str, Any] = {
            "variants": self.variants,
            "requests": self.requests,
        }
        (self.root / "world.json").write_text(json.dumps(world))
