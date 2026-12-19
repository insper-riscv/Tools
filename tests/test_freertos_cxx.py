"""Um programa C++ ligado com o `freertos.ld` gerado lança exceções.

Precisa do GCC com picolibc e `libstdc++` e do Spike (imagem `ci-elf`).
"""

import shutil
from pathlib import Path

import pytest
from cxx_support import MEMORY_MAP, RUNTIME, SPECS, has_libstdcxx
from freertos_support import freertos_platform
from support import GCC, check_equal, dump_platform, has_picolibc

from riscv_tools.compiler import gxx_for
from riscv_tools.memory_map import write_all
from riscv_tools.process import NO_LIMIT, run_tool
from riscv_tools.spike_exec import nm_listing, run_spike

SPIKE = "spike"
MARCH = "rv32i_zicsr"
PROGRAM = """\\
static int destroyed;
struct Guard {
    ~Guard() { ++destroyed; }
};
static int started;
struct Global {
    Global() { started = 7; }
};
static Global global;
static void thrower() {
    Guard a;
    Guard b;
    throw 42;
}
int main() {
    int caught = 0;
    try {
        thrower();
    } catch (int e) {
        caught = e;
    }
    if (started != 7) {
        return 2;
    }
    return (caught == 42 && destroyed == 2) ? 0 : 1;
}
"""


pytestmark = pytest.mark.skipif(
    not has_picolibc()
    or shutil.which(gxx_for({"gcc": GCC})) is None
    or shutil.which(SPIKE) is None
    or not has_libstdcxx("rv32i"),
    reason="needs a picolibc GCC with libstdc++ and Spike",
)


def test_a_throw_is_caught_with_the_freertos_script(tmp_path: Path) -> None:
    """Os construtores rodam e o desenrolador acha o `.eh_frame`."""
    platform = freertos_platform(crt0=None, atomics="out/atomics.c")
    platform |= MEMORY_MAP
    platform["generate"]["specs"] = SPECS
    platform["generate"]["syscalls"] = {"path": "out/syscalls.c"}
    (tmp_path / "platform.yaml").write_text(dump_platform(platform))
    write_all(tmp_path / "platform.yaml", tmp_path)
    source = tmp_path / "main.cc"
    source.write_text(PROGRAM)
    elf = tmp_path / "t.elf"
    objects: list[str] = []
    for source_c in (
        tmp_path / "out" / "syscalls.c",
        tmp_path / "out" / "atomics.c",
        RUNTIME,
    ):
        objects.append(str(tmp_path / f"{source_c.stem}.o"))
        run_tool(
            [
                GCC,
                f"-march={MARCH}",
                "-mabi=ilp32",
                "--specs=picolibc.specs",
                "-Os",
                "-c",
                str(source_c),
                "-o",
                objects[-1],
            ],
            check=True,
            timeout=NO_LIMIT,
        )
    run_tool(
        [
            gxx_for({"gcc": GCC}),
            f"-march={MARCH}",
            "-mabi=ilp32",
            "-Os",
            f"--specs={tmp_path / 'out' / 'cxx.specs'}",
            "-T",
            str(tmp_path / "out" / "freertos.ld"),
            str(source),
            *objects,
            "-o",
            str(elf),
        ],
        check=True,
        timeout=NO_LIMIT,
    )
    entry = next(
        int(line.split()[0], 16)
        for line in nm_listing("riscv32-unknown-elf-nm", elf).splitlines()
        if line.split()[-1] == "_start"
    )
    cmd = [SPIKE, f"--isa={MARCH}", "-m0x0:0x200000", "--disable-dtb"]
    done = run_spike([*cmd, f"--pc={entry:#x}", str(elf)], 20.0)
    check_equal(done.returncode, 0, done.stderr)
