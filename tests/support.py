"""Funções auxiliares compartilhadas pelos módulos de teste."""

import argparse
import json
import re
import shutil
import struct
import tempfile
from collections.abc import Container, Sequence
from pathlib import Path
from typing import Any, cast

import pytest
import yaml

from riscv_tools import cli, run_overrides
from riscv_tools.core_map.core_profile import legacy_to_core
from riscv_tools.extensions.sync import edits_of
from riscv_tools.htif import write_header
from riscv_tools.memory_choice.memory import parse_override
from riscv_tools.memory_map.layout import to_layout
from riscv_tools.process import NO_LIMIT, run_tool

GCC = "riscv32-unknown-elf-gcc"
OBJCOPY = "riscv32-unknown-elf-objcopy"
_ELFCLASS32 = 1
_ELFDATA2LSB = 1
_PHOFF, _PHENTSIZE, _SHENTSIZE = 52, 32, 40
ISA = {"base": "i", "default_ext": "", "canonical_order": "MAFDQLCBJTPVNH"}

# As regiões e as palavras reservadas de um mapa de plataforma pequeno,
# compartilhadas pelos testes dos arquivos gerados a partir de um mapa.
MAP_REGIONS: list[dict[str, Any]] = [
    {"name": "BOOT_MEMORY", "base": "0x0", "size": "2K", "exec": True},
    {"name": "INSTR", "base": "0x800", "size": "30K", "exec": True},
    {"name": "DATA", "base": "0x8000", "size": "160K", "kind": "ram"},
]
MAP_RESERVED: dict[str, Any] = {
    "stdout": {"base": "0x2FBE0", "size": "1K+8"},
    "tohost": {"base": "0x2FFE8", "size": "8"},
    "fromhost": {"base": "0x2FFF0", "size": "8"},
}


# Parte comum das plataformas de teste com Zicsr e as interrupções
# (perfil, extras, memórias e boot); o teste acrescenta os periféricos.
ZICSR_INTERRUPTS_PLATFORM: dict[str, Any] = {
    "profile": "rv32i_zicsr",
    "profiles": "matrix.yaml",
    "extras": ["Interrupts"],
    "regions": MAP_REGIONS,
    "reserved": MAP_RESERVED,
    "boot": {"entry": "0x800", "wait_restart": "0x100"},
}


def profile_matrix(*bases: str) -> dict[str, Any]:
    """Monta uma especificação de perfil com os nomes de base dados.

    As extensões são Zicsr, Zicntr (que implica Zicsr), Zifencei e M, e
    uma base cujo nome termina em `e` liga `RVE`.
    """
    extensions: list[dict[str, Any]] = [
        {"name": "Zicclsm", "config_key": "ISA_ZICCLSM"},
        {"name": "Zicsr", "config_key": "ISA_ZICSR"},
        {
            "name": "Zicntr",
            "config_key": "ISA_ZICNTR",
            "implies": ["ISA_ZICSR"],
        },
        {"name": "Zifencei", "config_key": "ISA_ZIFENCEI"},
        {"name": "M", "config_key": "ISA_M", "base_letter": "m"},
    ]
    return {
        "bases": [
            {"name": name, "config": {"RVE": name.endswith("e")}}
            for name in bases
        ],
        "extensions": extensions,
        "mutually_exclusive": [["Zicsr", "Zicntr"]],
    }


C_ADD_SOURCE = (
    '#include "rv32_test.h"\n'
    "int main(void) {\n"
    "    if (6 * 7 == 42) { RV32_PASS(); }\n"
    "    RV32_FAIL();\n"
    "    return 0;\n"
    "}\n"
)
C_MEM_SOURCE = (
    "// RV32_TEST_KIND: memory\n"
    '#include "rv32_test.h"\n'
    "volatile unsigned int results[1];\n"
    "int main(void) {\n"
    "    results[0] = 0x11111111u;\n"
    "    RV32_PASS();\n"
    "    return 0;\n"
    "}\n"
)


def has_picolibc() -> bool:
    """Diz se o gcc do PATH foi configurado com picolibc."""
    if shutil.which(GCC) is None:
        return False
    probe = run_tool(
        [
            GCC,
            "--specs=picolibc.specs",
            "-E",
            "-x",
            "c",
            "/dev/null",
            "-o",
            "/dev/null",
        ],
        check=False,
        capture_output=True,
        timeout=NO_LIMIT,
    )
    return probe.returncode == 0


def link_bare(
    sources: Sequence[Path],
    ld: Path,
    elf: Path,
    *,
    march: str = "rv32im",
    flags: Sequence[str] = (),
) -> None:
    """Liga os fontes com o script ld em elf, sem libc."""
    run_tool(
        [
            GCC,
            f"-march={march}",
            "-mabi=ilp32",
            *flags,
            "-nostdlib",
            "-nostartfiles",
            "-T",
            str(ld),
            *map(str, sources),
            "-o",
            str(elf),
        ],
        check=True,
        timeout=NO_LIMIT,
    )


def write_c_test(root: Path, name: str, source: str) -> None:
    """Grava c/<name>/src.c dentro de root."""
    directory = root / "c" / name
    directory.mkdir(parents=True)
    (directory / "src.c").write_text(source, encoding="utf-8")


def toolchain_section(**extra: Any) -> dict[str, Any]:
    """Dá a configuração `toolchain:` dos testes, com chaves extras."""
    return {"gcc": GCC, "objcopy": OBJCOPY, **extra}


def write_config(root: Path, config: dict[str, Any]) -> None:
    """Grava config como root/config.yaml."""
    (root / "config.yaml").write_text(yaml.safe_dump(config), encoding="utf-8")


def compile_args(
    root: Path, emit: str, only: str | list[str] | None = None
) -> argparse.Namespace:
    """Monta os argumentos já analisados de `riscv-tools compile`."""
    args = argparse.Namespace(
        config=str(root / "config.yaml"),
        manifest=None,
        manifest_per_test=None,
        root=str(root),
        emit=emit,
    )
    if only is not None:
        args.only = only
    return args


def _symbol_tables(symbols: dict[str, int]) -> tuple[bytes, bytes]:
    """Monta o conteúdo de .symtab e .strtab do ELF para os símbolos."""
    names = b"\0" + b"".join(n.encode() + b"\0" for n in symbols)
    offsets: dict[str, int] = {}
    pos = 1
    for n in symbols:
        offsets[n] = pos
        pos += len(n) + 1
    symtab = bytes(16) + b"".join(
        struct.pack("<IIIBBH", offsets[n], v, 4, 0, 0, 1)
        for n, v in symbols.items()
    )
    return symtab, names


def _elf_header(shoff: int, phnum: int) -> bytes:
    """Monta o cabeçalho de 52 bytes de um ELF RISC-V de 32 bits LE."""
    header = bytearray(52)
    header[:4] = b"\x7fELF"
    header[4], header[5] = _ELFCLASS32, _ELFDATA2LSB
    struct.pack_into(
        "<HHIIIIIHHHHHH",
        header,
        16,
        2,
        0xF3,
        1,
        0,
        _PHOFF,
        shoff,
        0,
        52,
        _PHENTSIZE,
        phnum,
        _SHENTSIZE,
        3,
        0,
    )
    return bytes(header)


def _program_headers(
    segments: list[tuple[int, bytes]], seg_offsets: list[int]
) -> bytes:
    """Monta um cabeçalho de programa PT_LOAD por segmento."""
    return b"".join(
        struct.pack(
            "<IIIIIIII", 1, off, addr, addr, len(data), len(data), 7, 4
        )
        for (addr, data), off in zip(segments, seg_offsets, strict=True)
    )


def build_elf(
    segments: list[tuple[int, bytes]], symbols: dict[str, int] | None = None
) -> bytes:
    """Monta um ELF de 32 bits com segmentos PT_LOAD e símbolos."""
    symtab, names = _symbol_tables(symbols or {})
    body = bytearray()
    seg_offsets: list[int] = []
    base = _PHOFF + _PHENTSIZE * len(segments)
    for _, data in segments:
        seg_offsets.append(base + len(body))
        body += data
    symtab_off = base + len(body)
    body += symtab
    names_off = base + len(body)
    body += names
    sections = bytes(_SHENTSIZE)
    sections += struct.pack(
        "<IIIIIIIIII", 0, 2, 0, 0, symtab_off, len(symtab), 2, 0, 4, 16
    )
    sections += struct.pack(
        "<IIIIIIIIII", 0, 3, 0, 0, names_off, len(names), 0, 0, 1, 0
    )
    return (
        _elf_header(base + len(body), len(segments))
        + _program_headers(segments, seg_offsets)
        + bytes(body)
        + sections
    )


def write_rv32_header(root: Path, tohost_addr: int) -> None:
    """Grava include/rv32_test.h, com tohost em tohost_addr."""
    include_dir = root / "include"
    include_dir.mkdir()
    write_header(tohost_addr, include_dir / "rv32_test.h")


def write_zicsr_platform(
    base: Path, platform: dict[str, Any], **changes: Any
) -> Path:
    """Grava uma matriz Zicsr e a plataforma com ``changes``."""
    spec = {
        "bases": [{"name": "rv32i", "config": {"num_regs": 32}}],
        "extensions": [{"name": "Zicsr", "config_key": "ISA_ZICSR"}],
    }
    (base / "matrix.yaml").write_text(yaml.safe_dump(spec))
    merged = yaml.safe_load(yaml.safe_dump(platform)) | changes
    path = base / "platform.yaml"
    path.write_text(dump_platform(merged))
    set_override(None)
    return path


def run_check_tree_main(
    monkeypatch: pytest.MonkeyPatch, root: Path, kind: str, only: str
) -> None:
    """Roda ``riscv-tools check-tree`` como a linha de comando faz."""
    monkeypatch.setattr(
        "sys.argv",
        [
            "riscv-tools",
            "--root",
            str(root),
            "check-tree",
            "--kind",
            kind,
            "--only",
            only,
        ],
    )
    cli.main()


def _detail(message: str, compared: str) -> str:
    """Junta a mensagem escrita à mão aos valores comparados."""
    return f"{message}: {compared}" if message else compared


def check(condition: object, message: str = "") -> None:
    """Falha o teste se a condição não for verdadeira.

    Parameters
    ----------
    condition : object
        O valor que tem de ser verdadeiro.
    message : str, optional
        A mensagem da falha.

    Raises
    ------
    AssertionError
        Se a condição for falsa.
    """
    if not condition:
        raise AssertionError(
            _detail(message, f"expected a true value: {condition!r}")
        )


def check_false(condition: object, message: str = "") -> None:
    """Falha o teste se a condição não for falsa.

    Parameters
    ----------
    condition : object
        O valor que tem de ser falso.
    message : str, optional
        A mensagem da falha.

    Raises
    ------
    AssertionError
        Se a condição for verdadeira.
    """
    if condition:
        raise AssertionError(
            _detail(message, f"expected a false value: {condition!r}")
        )


def check_equal(actual: object, expected: object, message: str = "") -> None:
    """Falha o teste se os dois valores não forem iguais.

    Parameters
    ----------
    actual : object
        O valor produzido pelo código em teste.
    expected : object
        O valor a que ele tem de ser igual.
    message : str, optional
        A mensagem da falha.

    Raises
    ------
    AssertionError
        Se os valores forem diferentes.
    """
    if actual != expected:
        raise AssertionError(_detail(message, f"{actual!r} != {expected!r}"))


def check_not_equal(actual: object, other: object, message: str = "") -> None:
    """Falha o teste se os dois valores não forem diferentes.

    Parameters
    ----------
    actual : object
        O valor produzido pelo código em teste.
    other : object
        O valor do qual ele tem de ser diferente.
    message : str, optional
        A mensagem da falha.

    Raises
    ------
    AssertionError
        Se os valores forem iguais.
    """
    if actual == other:
        raise AssertionError(_detail(message, f"{actual!r} == {other!r}"))


def _unaligned(text: str) -> str:
    """Tira o espaço antes dos dois-pontos das declarações VHDL."""
    return re.sub(r"(constant \w+|^\w+) +:", r"\1 :", text, flags=re.M)


def _check_text(item: str, container: str, message: str) -> None:
    """Falha o teste se o texto não tiver o item."""
    if item not in container:
        raise AssertionError(
            _detail(message, f"{item!r} not in {container!r}")
        )


def check_in(
    item: object, container: Container[Any], message: str = ""
) -> None:
    """Falha o teste se o item não estiver no contêiner.

    Parameters
    ----------
    item : object
        O elemento a procurar.
    container : Container of Any
        A coleção que tem de contê-lo.
    message : str, optional
        A mensagem da falha.

    Raises
    ------
    AssertionError
        Se o item faltar.
    """
    if isinstance(item, str) and isinstance(container, str):
        # O alinhamento das declarações VHDL não é o que se confere.
        _check_text(_unaligned(item), _unaligned(container), message)
        return
    if item not in container:
        raise AssertionError(
            _detail(message, f"{item!r} not in {container!r}")
        )


def check_not_in(
    item: object, container: Container[Any], message: str = ""
) -> None:
    """Falha o teste se o item estiver no contêiner.

    Parameters
    ----------
    item : object
        O elemento que tem de faltar.
    container : Container of Any
        A coleção que não pode contê-lo.
    message : str, optional
        A mensagem da falha.

    Raises
    ------
    AssertionError
        Se o item estiver presente.
    """
    if item in container:
        raise AssertionError(_detail(message, f"{item!r} in {container!r}"))


def check_is(actual: object, expected: object, message: str = "") -> None:
    """Falha o teste se os dois nomes não forem o mesmo objeto.

    Parameters
    ----------
    actual : object
        O valor produzido pelo código em teste.
    expected : object
        O objeto que ele tem de ser.
    message : str, optional
        A mensagem da falha.

    Raises
    ------
    AssertionError
        Se forem objetos diferentes.
    """
    if actual is not expected:
        raise AssertionError(
            _detail(message, f"{actual!r} is not {expected!r}")
        )


def check_is_not(actual: object, other: object, message: str = "") -> None:
    """Falha o teste se os dois nomes forem o mesmo objeto.

    Parameters
    ----------
    actual : object
        O valor produzido pelo código em teste.
    other : object
        O objeto que ele não pode ser.
    message : str, optional
        A mensagem da falha.

    Raises
    ------
    AssertionError
        Se forem o mesmo objeto.
    """
    if actual is other:
        raise AssertionError(_detail(message, f"{actual!r} is {other!r}"))


def require_str(value: str | None, message: str = "") -> str:
    """Devolve o texto, falhando o teste se ele for None.

    Parameters
    ----------
    value : str or None
        O texto que tem de existir.
    message : str, optional
        A mensagem da falha.

    Returns
    -------
    str
        O texto, com o tipo restrito a não None.

    Raises
    ------
    AssertionError
        Se o valor for None.
    """
    if value is None:
        raise AssertionError(message or "expected a value, got None")
    return value


def read_manifest(project: Path, flavor: str) -> list[dict[str, Any]]:
    """Lê o manifesto que uma compilação gravou na pasta de build.

    Parameters
    ----------
    project : Path
        A raiz do projeto.
    flavor : str
        A subpasta do build, como `real` ou `sim`.

    Returns
    -------
    list of dict of str to Any
        As entradas do manifesto.
    """
    path = project / "build" / flavor / "manifest.json"
    return json.loads(path.read_text())


def dump_platform(platform: dict[str, Any]) -> str:
    """Grava uma plataforma em YAML, com o bloco `core`.

    Os testes descrevem a plataforma pelo nome de um perfil e pelos
    extras, e o arquivo que o Tools lê tem o bloco `core` equivalente.
    """
    data = dict(platform)
    if "profile" in data or "extras" in data:
        extras = cast("list[Any]", data.pop("extras", None) or [])
        core = legacy_to_core(
            str(data.pop("profile", "rv32i")),
            [str(e) for e in extras],
        )
        data = {"core": core, **data}
    return yaml.safe_dump(to_layout(data), sort_keys=False)


# Um bloco de memória da menor plataforma, com todo segmento no chip.
MEMORY_TEXT = (
    "memory:\n"
    "  boot:\n    base: 0x0\n    size: 4K\n"
    "  instructions:\n"
    "    - type: onchip\n      base: 0x1000\n      size: 8K\n"
    "  data:\n"
    "    - type: onchip\n      base: 0x40000000\n      size: 64K\n"
)


def ghdl_syntax_errors(source: Path) -> list[str]:
    """Dá os erros de sintaxe que o GHDL acha num arquivo VHDL.

    Os pacotes e entidades do projeto não estão na biblioteca work, por
    isso só contam os erros que não são de unidades ausentes. O teste é
    pulado quando o GHDL não está instalado.
    """
    ghdl = shutil.which("ghdl")
    if ghdl is None:
        pytest.skip("ghdl not installed")
    done = run_tool(
        [ghdl, "-s", "--std=08", str(source)],
        capture_output=True,
        text=True,
        check=False,
        timeout=NO_LIMIT,
    )
    return [
        line
        for line in (done.stdout + done.stderr).splitlines()
        if "error" in line
        and "not found in library" not in line
        and "no unit" not in line
        and "was not analysed" not in line
    ]


def fake_which(monkeypatch: pytest.MonkeyPatch) -> None:
    """Deixa o `Tool` achar todo programa, num teste que simula."""

    def found(name: str) -> str:
        return name if name.startswith("/") else f"/usr/bin/{name}"

    monkeypatch.setattr("riscv_tools.process.shutil.which", found)


REAL_PLATFORM = Path(__file__).resolve().parent / "fixtures" / "real_platform"
DE0CV_PLATFORM = "src/cyclone-v/de0-cv/platform.yaml"


def write_full_matrix(path: Path) -> None:
    """Reescreve uma matriz de perfis com todas as extensões da tabela.

    Parameters
    ----------
    path : Path
        O `matrix.yaml` do workspace, mudado no lugar.
    """
    with tempfile.TemporaryDirectory() as work:
        core = Path(work)
        (core / "paths.yaml").write_text("repository: Core\n", "utf-8")
        (core / "src/Zicsr").mkdir(parents=True)
        (core / "src/Zicsr/boot.inc").write_text("", "utf-8")
        edit = edits_of(core)["profiles/matrix.yaml"]
    path.write_text(edit(path.read_text("utf-8")), "utf-8")


def write_de0cv(root: Path, core: dict[str, Any]) -> Path:
    """Copia a plataforma real da DE0-CV para `root`, com `core` mudado.

    Parameters
    ----------
    root : Path
        A pasta que recebe o workspace.
    core : dict of {str: Any}
        As chaves do bloco `core` a definir.

    Returns
    -------
    Path
        O arquivo da plataforma.
    """
    shutil.copytree(REAL_PLATFORM, root, dirs_exist_ok=True)
    path = root / DE0CV_PLATFORM
    data = yaml.safe_load(path.read_text("utf-8"))
    data["core"].update(core)
    path.write_text(yaml.safe_dump(data, sort_keys=False), "utf-8")
    return path


def set_override(name: str | None) -> None:
    """Ativa o perfil de `--profile` (None volta ao da plataforma)."""
    run_overrides.update(profile=name)


def set_memory_override(text: str | None) -> None:
    """Ativa as memórias de `--memory` (None volta às da plataforma)."""
    run_overrides.update(memory=None if text is None else parse_override(text))
