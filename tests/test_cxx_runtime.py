"""Testes de ponta a ponta de programas C++ na picolibc, no Spike.

Eles precisam de um GCC configurado com picolibc cuja toolchain também
traga a `libstdc++` para `rv32i` e `rv32im` (a imagem `ci-elf` do
repositório Infra, com C++), e do Spike. O arquivo de specs e as
chamadas de sistema vêm do gerador, como um projeto os recebe.
"""

import copy
import shutil
from pathlib import Path
from typing import Any

import pytest
from cxx_support import MEMORY_MAP, RUNTIME, SPECS, has_libstdcxx
from support import (
    GCC,
    ISA_SECTION,
    dump_platform,
    has_picolibc,
    tc,
)

from riscv_tools.compiler import (
    BuildSetup,
    CxxLibraryMissingError,
    LinkSetup,
    compile_test,
    gxx_for,
    require_libstdcxx,
)
from riscv_tools.memory_map import write_all
from riscv_tools.process import run_tool
from riscv_tools.spike_exec import nm_listing

NM = "riscv32-unknown-elf-nm"
SPIKE = "spike"
PLATFORM: dict[str, Any] = {
    **MEMORY_MAP,
    "boot": {"entry": "0x800", "wait_restart": "0x100"},
    "generate": {
        "specs": SPECS,
        "syscalls": {"path": "out/syscalls.c"},
    },
}

# Impede o otimizador de remover uma alocação cujo resultado só é
# comparado com nulo. O C++ pode descartar `new` e `malloc` quando nada
# lê o bloco, o que esconderia a falha que o teste procura.
SINK = (
    "static inline void sink(void *p) {\n"
    '    asm volatile("" :: "r"(p) : "memory");\n'
    "}\n"
)

# Cada programa retorna 0 quando se comporta como o C++ exige e, caso
# contrário, um código que diz o que falhou. O _exit o entrega ao Spike.
PROGRAMS: dict[str, str] = {
    "global_constructor": """\
static int value;
struct Global {
    Global() { value = 7; }
};
static Global global;
int main() { return value == 7 ? 0 : 1; }
""",
    "virtual_new_delete": """\
static int live;
struct Base {
    Base() { ++live; }
    virtual ~Base() { --live; }
    virtual int f() const { return 1; }
};
struct Derived : Base {
    int f() const override { return 7; }
};
int main() {
    Base *p = new Derived;
    const int during = live;
    const int r = p->f();
    delete p;
    return (r == 7 && during == 1 && live == 0) ? 0 : 1;
}
""",
    "array_vector": """\
#include <array>
#include <vector>
int main() {
    std::array<int, 4> a{1, 2, 3, 4};
    std::vector<int> v;
    for (int i = 0; i < 100; ++i) v.push_back(i);
    int sum = 0;
    for (int x : v) sum += x;
    for (int x : a) sum += x;
    return sum == 4950 + 10 ? 0 : 1;
}
""",
    "throw_catch": """\
static int destroyed;
struct Guard {
    ~Guard() { ++destroyed; }
};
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
    return (caught == 42 && destroyed == 2) ? 0 : 1;
}
""",
    "bad_alloc_is_thrown": "#include <new>\n"
    + SINK
    + """\
int main() {
    try {
        char *p = new char[1u << 30];
        sink(p);
        delete[] p;
        return 1;
    } catch (const std::bad_alloc &) {
        return 0;
    }
}
""",
    "nothrow_returns_null": "#include <new>\n"
    + SINK
    + """\
int main() {
    char *p = new (std::nothrow) char[1u << 30];
    sink(p);
    return p == nullptr ? 0 : 2;
}
""",
    "malloc_sets_enomem": "#include <errno.h>\n#include <stdlib.h>\n"
    + SINK
    + """\
int main() {
    errno = 0;
    void *p = malloc(1u << 30);
    sink(p);
    return (p == nullptr && errno == ENOMEM) ? 0 : 3;
}
""",
    "heap_ends_with_the_ram": "#include <stdlib.h>\n"
    + SINK
    + """\
int main() {
    int blocks = 0;
    for (;;) {
        void *p = malloc(1024);
        sink(p);
        if (p == nullptr) break;
        ++blocks;
    }
    return (blocks > 32 && blocks < 64) ? 0 : 4;
}
""",
    "no_exceptions": """\
static int live;
struct Base {
    Base() { ++live; }
    virtual ~Base() { --live; }
    virtual int f() const { return 1; }
};
struct Derived : Base {
    int f() const override { return 7; }
};
int main() {
    Base *p = new Derived;
    const int r = p->f();
    delete p;
    return (r == 7 && live == 0) ? 0 : 1;
}
""",
}

# O mapa de memória do arquivo de specs gerado, para um link sem ele.
DEFSYMS = [
    "-Wl,--defsym=__flash=0x800",
    "-Wl,--defsym=__flash_size=0xFF800",
    "-Wl,--defsym=__ram=0x100000",
    "-Wl,--defsym=__ram_size=0xFFBE0",
]

VARIANTS = {"rv32i": "", "rv32im": "// RV32_EXT: M\n"}


def _small_ram() -> dict[str, Any]:
    """Monta uma plataforma com 64 KiB de RAM."""
    small = copy.deepcopy(PLATFORM)
    for region in small["regions"]:
        if region["name"] == "DATA":
            region["size"] = "64K"
    small["reserved"] = {
        "stdout": {"base": "0x10FBE0", "size": "1K+8"},
        "tohost": {"base": "0x10FFE8", "size": "8"},
        "fromhost": {"base": "0x10FFF0", "size": "8"},
    }
    return small


pytestmark = pytest.mark.skipif(
    not has_picolibc()
    or shutil.which(gxx_for(tc({"gcc": GCC}))) is None
    or shutil.which(SPIKE) is None
    or not has_libstdcxx("rv32i")
    or not has_libstdcxx("rv32im"),
    reason=f"needs {GCC} with picolibc and libstdc++, g++ and {SPIKE}",
)


def _entry(elf: Path) -> int:
    """Lê o endereço de `_start`."""
    out = nm_listing(NM, elf)
    for line in out.splitlines():
        fields = line.split()
        if fields[-1] == "_start":
            return int(fields[0], 16)
    raise AssertionError("no _start in the ELF")


def _run(
    tmp_path: Path,
    name: str,
    variant: str,
    *flags: str,
    own_specs: bool = True,
    platform: dict[str, Any] | None = None,
) -> int:
    """Compila um programa com os arquivos gerados e o roda no Spike.

    Com `own_specs` falso, o link passa por `picolibcpp.specs` e o mapa
    de memória vem de opções `--defsym`, não do arquivo de specs gerado.
    `platform` substitui o mapa de memória do programa.
    """
    (tmp_path / "platform.yaml").write_text(
        dump_platform(platform or PLATFORM)
    )
    write_all(tmp_path / "platform.yaml", tmp_path)
    src = tmp_path / name / "src.cc"
    src.parent.mkdir()
    src.write_text(VARIANTS[variant] + PROGRAMS[name])
    setup = BuildSetup(
        toolchain=tc(
            {
                "gcc": GCC,
                "objcopy": "riscv32-unknown-elf-objcopy",
                "libc": "picolibc",
                "cxx": True,
                "cxx_options": list(flags),
                **(
                    {"specs": str(tmp_path / "out" / "cxx.specs")}
                    if own_specs
                    else {}
                ),
            }
        ),
        isa=ISA_SECTION,
        default_timeout_seconds=5.0,
        include_dir=tmp_path,
        link=LinkSetup(
            extra_sources=[RUNTIME, tmp_path / "out" / "syscalls.c"],
            link_flags=[] if own_specs else DEFSYMS,
        ),
    )
    compile_test(setup, src, f"{name}_{variant}", tmp_path / "build")
    elf = tmp_path / "build" / f"{name}_{variant}.elf"
    done = run_tool(
        [
            SPIKE,
            "--isa=rv32im",
            "-m0x0:0x200000",
            "--disable-dtb",
            f"--pc={_entry(elf):#x}",
            str(elf),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=20,
    )
    return done.returncode


@pytest.mark.parametrize("variant", sorted(VARIANTS))
@pytest.mark.parametrize(
    "name", ["global_constructor", "virtual_new_delete", "array_vector"]
)
def test_cxx_programs_run(tmp_path: Path, name: str, variant: str) -> None:
    """Construtores, chamadas virtuais, new, delete e os contêineres."""
    assert _run(tmp_path, name, variant) == 0


@pytest.mark.parametrize("variant", sorted(VARIANTS))
def test_throw_and_catch_run_the_destructors(
    tmp_path: Path, variant: str
) -> None:
    """O unwinder acha os frames que os objetos de partida registram."""
    assert _run(tmp_path, "throw_catch", variant) == 0


@pytest.mark.parametrize("variant", sorted(VARIANTS))
def test_no_exceptions_no_rtti_runs(tmp_path: Path, variant: str) -> None:
    """Com as opções que economizam espaço, ainda linka e roda."""
    assert (
        _run(
            tmp_path, "no_exceptions", variant, "-fno-exceptions", "-fno-rtti"
        )
    ) == 0


def test_a_variant_without_libstdcxx_is_refused() -> None:
    """A toolchain pode não ter uma variante, e a mensagem a cita."""
    if has_libstdcxx("rv32ima"):
        pytest.skip("this toolchain has libstdc++ for rv32ima as well")
    with pytest.raises(CxxLibraryMissingError, match="rv32ima"):
        require_libstdcxx(tc({"gcc": GCC}), "rv32ima", "ilp32")


@pytest.mark.parametrize("variant", sorted(VARIANTS))
def test_cxx_links_without_a_specs_file(tmp_path: Path, variant: str) -> None:
    """Só com `libc: picolibc` e `cxx` a exceção também é capturada."""
    assert _run(tmp_path, "throw_catch", variant, own_specs=False) == 0


@pytest.mark.parametrize("variant", sorted(VARIANTS))
@pytest.mark.parametrize(
    "name",
    ["bad_alloc_is_thrown", "nothrow_returns_null", "malloc_sets_enomem"],
)
def test_an_allocation_beyond_the_ram_fails_as_cxx_says(
    tmp_path: Path, name: str, variant: str
) -> None:
    """`new` lança, `nothrow` dá nulo e `malloc` define ENOMEM."""
    assert _run(tmp_path, name, variant) == 0


@pytest.mark.parametrize("variant", sorted(VARIANTS))
def test_the_heap_ends_with_the_ram(tmp_path: Path, variant: str) -> None:
    """Uma RAM de 64 KiB dá alguns blocos de 1 KiB, menos de 64."""
    assert (
        _run(
            tmp_path,
            "heap_ends_with_the_ram",
            variant,
            platform=_small_ram(),
        )
    ) == 0
