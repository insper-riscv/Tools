"""Imagem e `libs-build` de mentira para os testes do `build-libs`."""

import hashlib
import json
from pathlib import Path

from multilib_support import FakeToolchain

IM_ARCH = "rv32i2p1_m2p0_zmmul1p0"
PICOLIBC = "2ae376c6cdf4fef90ca2388ecf7a07457fa63cff"
GCC_COMMIT = "317ee3dd0f45156fbfbd112db9899e0933fb2911"
# A variante fora da lista: C com os atalhos da base `Zc`.
CUSTOM_MARCH = "rv32imc_zmmul_zca_zcb_zcmp"
CUSTOM_ARCH = "rv32i2p1_m2p0_c2p0_zmmul1p0_zca1p0_zcb1p0_zcmp1p0"
_FILES = ("libc.a", "libm.a", "libstdc++.a", "libsupc++.a")

_FAKE_BUILDER = """#!/bin/bash
set -eu
if [ "$1" = --digest ]; then
  cat "$(dirname "$0")/digest.txt" 2>/dev/null || exit 2
  exit 0
fi
while [ "$#" -gt 0 ]; do
  case "$1" in
    --march) march="$2" ;;
    --mabi) mabi="$2" ;;
    --width) width="$2" ;;
    --out) out="$2" ;;
    --threads) threads="$2" ;;
  esac
  shift 2
done
echo "$march $mabi $width${threads:+ $threads $LIBS_PTHREAD_INCLUDE}" \\
  >> "$(dirname "$0")/calls.txt"
[ -z "${LIBS_BUILD_FAIL:-}" ] || { echo "no meson" >&2; exit 3; }
mkdir -p "$out"
for name in libc.a libm.a libgcc.a libstdc++.a libsupc++.a; do
  echo "$name of $march" > "$out/$name"
done
echo "crtbegin" > "$out/crtbegin.o"
echo "crtend" > "$out/crtend.o"
mkdir -p "$out/include/bits"
echo "cfg" > "$out/include/bits/c++config.h"
echo "crt0" > "$out/crt0.o"
echo "ld" > "$out/picolibc.ld"
cat > "$out/stamp.json" <<STAMP
{"march": "$march", "mabi": "$mabi", "width": $width,
 "threads": "${threads:-single}",
 "picolibc_commit": "%(picolibc)s", "gcc_commit": "%(gcc)s",
 "sha256": {$(for name in libc.a libm.a libgcc.a libstdc++.a libsupc++.a; do
   printf '"%%s": "%%s",' "$name" "$(sha256sum "$out/$name" | cut -d' ' -f1)"
 done | sed 's/,$//')}}
STAMP
"""


def install_image(fake: FakeToolchain) -> Path:
    """Grava os arquivos de tag da imagem ao lado do driver de mentira.

    Parameters
    ----------
    fake : FakeToolchain
        A toolchain de mentira, já instalada.

    Returns
    -------
    Path
        A pasta da toolchain, a que fica acima do driver.
    """
    prefix = fake.root.parent
    (prefix / ".tag").write_text(f"{GCC_COMMIT}\n16.1.0 test\n", "utf-8")
    (prefix / ".picolibc.tag").write_text(f"{PICOLIBC}\n1.8.12\n", "utf-8")
    fake.request("rv32im", "ilp32", IM_ARCH, "rv32im_zmmul/ilp32")
    fake.request(CUSTOM_MARCH, "ilp32", CUSTOM_ARCH, "rv32im_zmmul/ilp32")
    fake.request("rv32i_zicsr", "ilp32", "rv32i2p1_zicsr2p0", ".")
    return prefix


def install_builder(folder: Path) -> Path:
    """Grava um `libs-build` que segue a interface da Infra.

    Parameters
    ----------
    folder : Path
        Onde gravar. O programa registra cada chamada em `calls.txt` ao
        lado dele.

    Returns
    -------
    Path
        O programa.
    """
    folder.mkdir(parents=True, exist_ok=True)
    program = folder / "libs-build"
    program.write_text(
        _FAKE_BUILDER % {"picolibc": PICOLIBC, "gcc": GCC_COMMIT}, "utf-8"
    )
    program.chmod(0o755)
    return program


def calls(folder: Path) -> list[str]:
    """Lê os argumentos de cada chamada do construtor de mentira.

    Parameters
    ----------
    folder : Path
        A pasta do construtor de mentira.

    Returns
    -------
    list of str
        Um texto `march mabi width` por chamada.
    """
    path = folder / "calls.txt"
    return path.read_text("utf-8").splitlines() if path.exists() else []


def write_folder(folder: Path, march: str, mabi: str, width: int) -> None:
    """Grava uma pasta de bibliotecas como o `libs-build` faz.

    Parameters
    ----------
    folder : Path
        A pasta.
    march : str
        O `-march` do carimbo.
    mabi : str
        O `-mabi` do carimbo.
    width : int
        A largura do carimbo.
    """
    folder.mkdir(parents=True, exist_ok=True)
    hashes: dict[str, str] = {}
    for name in _FILES:
        (folder / name).write_text(f"{name}\n", "utf-8")
        hashes[name] = hashlib.sha256((folder / name).read_bytes()).hexdigest()
    (folder / "include" / "bits").mkdir(parents=True, exist_ok=True)
    (folder / "include" / "bits" / "c++config.h").write_text("cfg", "utf-8")
    (folder / "crt0.o").write_text("crt0\n", "utf-8")
    (folder / "picolibc.ld").write_text("ld\n", "utf-8")
    stamp = {
        "march": march,
        "mabi": mabi,
        "width": width,
        "picolibc_commit": PICOLIBC,
        "gcc_commit": GCC_COMMIT,
        "sha256": hashes,
    }
    (folder / "stamp.json").write_text(json.dumps(stamp), "utf-8")


def command_of(gcc: str, root: Path, builder: Path, march: str) -> list[str]:
    """Monta a linha de `build-libs` de uma imagem de mentira.

    Parameters
    ----------
    gcc : str
        O driver de mentira.
    root : Path
        A pasta que recebe o `cache`.
    builder : Path
        O `libs-build` de mentira.
    march : str
        O `-march` do pedido. A ABI é `ilp32`.

    Returns
    -------
    list of str
        Os argumentos depois de `riscv-tools`.
    """
    named = {
        "--gcc": gcc,
        "--cache": str(root / "cache"),
        "--libs-build": str(builder),
        "--march": march,
        "--mabi": "ilp32",
    }
    return ["build-libs", *(item for pair in named.items() for item in pair)]
