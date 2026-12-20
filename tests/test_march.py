"""Testes do `-march`, do `-mabi` e do multilib de um núcleo."""

import shutil
import subprocess
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from support import GCC, check_equal, check_in

from riscv_tools import profiles
from riscv_tools.libs_build import BUILDER, generator_available
from riscv_tools.libs_build.image import root_libgcc_only, toolchain_prefix
from riscv_tools.memory_map.core_profile import legacy_to_core
from riscv_tools.memory_map.march import abi_of, march_of, multilib_of
from riscv_tools.process import NO_LIMIT, run_tool

MATRIX = (
    Path(__file__).resolve().parent
    / "fixtures"
    / "real_platform"
    / "Core"
    / "profiles"
    / "matrix.yaml"
)
PROFILES = profiles.expand(profiles.load_spec(MATRIX))
# O mapa medido na imagem ci-elf (GCC 16.1.0): base, multiplicação e a
# biblioteca do picolibc que o par `-march` e `-mabi` escolhe.
ORACLE = {
    ("i", "none"): ".",
    ("i", "zmmul"): "rv32i_zmmul/ilp32",
    ("i", "m"): "rv32im_zmmul/ilp32",
    ("e", "none"): "rv32e/ilp32e",
    ("e", "zmmul"): "rv32e_zmmul/ilp32e",
    ("e", "m"): "rv32em_zmmul/ilp32e",
}
HINTS = ["Zihintntl", "Zihintpause"]
NO_EXTRAS: list[str] = []


def _multiplication(generics: Any) -> str:
    """Nomeia a multiplicação do perfil: `m`, `zmmul` ou `none`."""
    if generics.get("ISA_M"):
        return "m"
    return "zmmul" if generics.get("ISA_ZMMUL") else "none"


def _cases() -> list[tuple[str, dict[str, Any], str]]:
    """Lista cada perfil com e sem os extras de dica.

    Returns
    -------
    list of tuple of (str, dict, str)
        O nome do perfil, o bloco `core` dele e o multilib que o oráculo
        espera para ele.
    """
    cases: list[tuple[str, dict[str, Any], str]] = []
    for profile in PROFILES:
        base = "e" if profile.generics.get("RVE") else "i"
        want = ORACLE[base, _multiplication(profile.generics)]
        for extras in (NO_EXTRAS, HINTS):
            core = legacy_to_core(profile.name, extras)
            cases.append((profile.name, core, want))
    return cases


CASES = _cases()


def test_the_matrix_has_480_profiles_and_960_cases() -> None:
    """A matriz do Core se expande em 480 perfis."""
    check_equal(len(PROFILES), 480)
    check_equal(len(CASES), 960)


def test_every_profile_has_one_of_the_six_multilibs() -> None:
    """Cada perfil leva ao multilib da tabela medida."""
    counts: Counter[str] = Counter()
    for name, core, want in CASES:
        found = multilib_of(core)
        check_equal(found, want, f"{name} {core['extensions']}")
        counts[found] += 1
    check_equal(set(counts), set(ORACLE.values()))
    # 80 perfis por biblioteca, vezes dois pelas extras de dica.
    check_equal(set(counts.values()), {160})


def test_the_march_lists_what_the_core_has() -> None:
    """O `-march` tem a base e toda extensão, sem extras do RTL."""
    for name, core, _ in CASES:
        march = march_of(core)
        head, *tokens = march.split("_")
        base = f"rv32{core['base'].lower()}"
        check_equal(head, base + ("m" if "M" in core["extensions"] else ""))
        for ext in core["extensions"]:
            if ext not in ("M", "Interrupts", "Sscofpmf", "AccessFaults"):
                check_in(ext.lower(), tokens, f"{name}: {march}")
        wants_csr = {"Zicsr", "Zicntr", "Zihpm"} & set(core["extensions"])
        check_equal("zicsr" in tokens, bool(wants_csr), f"{name}: {march}")
        check_equal(len(tokens), len(set(tokens)), march)


def test_the_march_follows_the_order_of_the_matrix() -> None:
    """Os nomes vêm na ordem da matriz, com as dicas no fim."""
    core = legacy_to_core(
        "rv32im_zicclsm_zicntr_zihpm_zifencei_zimop_zicond",
        ["Zihintpause", "Zihintntl", "Interrupts", "Sscofpmf"],
    )
    check_equal(
        march_of(core),
        "rv32im_zicclsm_zicsr_zicntr_zihpm_zifencei_zimop_zicond"
        "_zihintntl_zihintpause",
    )
    check_equal(abi_of(core), "ilp32")
    check_equal(multilib_of(core), "rv32im_zmmul/ilp32")


@pytest.mark.parametrize(
    ("profile", "extras", "march", "abi", "multilib"),
    [
        ("rv32i", [], "rv32i", "ilp32", "."),
        ("rv32e", [], "rv32e", "ilp32e", "rv32e/ilp32e"),
        ("rv32im", [], "rv32im", "ilp32", "rv32im_zmmul/ilp32"),
        ("rv64i", [], "rv64i", "lp64", "rv64i/lp64"),
        ("rv64im", [], "rv64im", "lp64", "rv64im_zmmul/lp64"),
        ("rv64e", [], "rv64e", "lp64e", "rv64e/lp64e"),
        ("rv32e_zmmul", [], "rv32e_zmmul", "ilp32e", "rv32e_zmmul/ilp32e"),
        ("rv32em", [], "rv32em", "ilp32e", "rv32em_zmmul/ilp32e"),
        (
            "rv32i_zicntr",
            ["Interrupts"],
            "rv32i_zicsr_zicntr",
            "ilp32",
            ".",
        ),
        (
            "rv32i_zmmul_zihpm",
            ["Zihintpause", "AccessFaults"],
            "rv32i_zicsr_zihpm_zmmul_zihintpause",
            "ilp32",
            "rv32i_zmmul/ilp32",
        ),
    ],
)
def test_march_abi_and_multilib_of_known_cores(
    profile: str, extras: list[str], march: str, abi: str, multilib: str
) -> None:
    """Conferências pontuais dos três valores."""
    core = legacy_to_core(profile, extras)
    check_equal(march_of(core), march)
    check_equal(abi_of(core), abi)
    check_equal(multilib_of(core), multilib)


@pytest.mark.parametrize(
    ("base", "extensions", "multilib"),
    [
        ("I", ["Zca"], "rv32ic_zca/ilp32"),
        ("I", ["Zcb"], "rv32ic_zca/ilp32"),
        ("I", ["Zmmul", "Zcmop"], "rv32ic_zmmul_zca/ilp32"),
        ("I", ["M", "Zce"], "rv32imc_zmmul_zca/ilp32"),
        ("E", ["Zcmp", "Zcmt"], "rv32ec_zca/ilp32e"),
        ("E", ["M", "Zca"], "rv32emc_zmmul_zca/ilp32e"),
    ],
)
def test_the_compressed_extensions_take_the_zca_multilib(
    base: str, extensions: list[str], multilib: str
) -> None:
    """Toda extensão Zc liga com a biblioteca feita com Zca."""
    core = {"xlen": 32, "base": base, "extensions": extensions}
    check_equal(multilib_of(core), multilib)


def test_case_and_order_of_the_block_do_not_matter() -> None:
    """Os nomes do bloco não diferenciam maiúsculas."""
    mixed = {"xlen": 32, "base": "i", "extensions": ["ZICNTR", "m", "zicclsm"]}
    check_equal(march_of(mixed), "rv32im_zicclsm_zicsr_zicntr")


def test_a_64_bit_core_has_an_abi_and_a_multilib() -> None:
    """A imagem tem os multilibs RV64, nomeados como os RV32."""
    core = {"xlen": 64, "base": "I", "extensions": ["M"]}
    check_equal(march_of(core), "rv64im")
    check_equal(abi_of(core), "lp64")
    check_equal(abi_of({**core, "base": "E"}), "lp64e")
    check_equal(multilib_of(core), "rv64im_zmmul/lp64")
    check_equal(multilib_of({**core, "base": "E"}), "rv64em_zmmul/lp64e")


def _gcc(args: list[str]) -> str:
    """Roda o gcc com os argumentos e devolve o que ele imprime."""
    done = run_tool(
        [GCC, *args],
        check=True,
        capture_output=True,
        text=True,
        timeout=NO_LIMIT,
    )
    return done.stdout.strip()


def _lib_dir(path: str) -> str:
    """Nomeia a pasta multilib em que um caminho de biblioteca está."""
    rest = path.split("riscv32-unknown-elf/lib/", 1)[1]
    return rest.rsplit("/", 1)[0] if "/" in rest else "."


def _libgcc_errors(name: str, flags: list[str], directory: str) -> list[str]:
    """Confere a `libgcc` que o compilador escolhe para um perfil.

    Ela prova a escolha, menos na imagem que só traz a da variante
    padrão e deixa as outras ao `libs-build`.

    Parameters
    ----------
    name : str
        O nome do perfil.
    flags : list of str
        As opções `-march` e `-mabi`.
    directory : str
        A pasta multilib do par.

    Returns
    -------
    list of str
        O que está errado. Vazia quando nada está.
    """
    generated = root_libgcc_only(toolchain_prefix(GCC))
    generated = generated and generator_available(BUILDER, GCC)
    if directory != "." and generated:
        return []
    libgcc = Path(_gcc([*flags, "-print-libgcc-file-name"]))
    folder = libgcc.parent.as_posix()
    if not libgcc.is_file():
        return [f"{name}: libgcc.a missing for {flags}"]
    if directory != "." and not folder.endswith(directory):
        return [f"{name}: libgcc.a comes from {folder}"]
    return []


def _probe(case: tuple[str, dict[str, Any], str]) -> list[str]:
    """Compila com o par e confere as bibliotecas que ele escolhe.

    Parameters
    ----------
    case : tuple of (str, dict, str)
        O nome do perfil, o bloco dele e o multilib que o oráculo quer.

    Returns
    -------
    list of str
        O que está errado no perfil. Vazia quando o compilador aceita o
        par e as bibliotecas existem.
    """
    name, core, want = case
    flags = [f"-march={march_of(core)}", f"-mabi={abi_of(core)}"]
    bad: list[str] = []
    try:
        _gcc([*flags, "-S", "-x", "c", "/dev/null", "-o", "/dev/null"])
        directory = _gcc([*flags, "-print-multi-directory"])
        if directory != want:
            bad.append(f"{name}: multilib {directory!r}, expected {want!r}")
        bad += _libgcc_errors(name, flags, directory)
        generated = generator_available(BUILDER, GCC)
        for lib in () if generated else ("libc.a", "crt0-hosted.o"):
            path = _gcc([*flags, f"-print-file-name={lib}"])
            if not Path(path).is_file():
                bad.append(f"{name}: {lib} missing for {flags}")
            elif _lib_dir(path) != directory:
                bad.append(f"{name}: {lib} comes from {_lib_dir(path)}")
    except subprocess.CalledProcessError as error:
        bad.append(f"{name}: {flags} refused: {error.stderr.strip()}")
    return bad


@pytest.mark.skipif(shutil.which(GCC) is None, reason=f"needs {GCC} on PATH")
def test_the_compiler_has_a_multilib_for_each_of_the_960_cases() -> None:
    """O GCC aceita cada par e escolhe a biblioteca da tabela."""
    with ThreadPoolExecutor(max_workers=4) as pool:
        wrong = [bad for found in pool.map(_probe, CASES) for bad in found]
    check_equal(wrong, [], "\n".join(wrong[:10]))


RV64_CASES = [
    (name, legacy_to_core(name, extras), want)
    for name, extras, want in (
        ("rv64i", NO_EXTRAS, "rv64i/lp64"),
        ("rv64i_zmmul_zicsr", HINTS, "rv64i_zmmul/lp64"),
        ("rv64im_zicntr_zifencei_zicond", NO_EXTRAS, "rv64im_zmmul/lp64"),
        ("rv64e", NO_EXTRAS, "rv64e/lp64e"),
        ("rv64e_zmmul", HINTS, "rv64e_zmmul/lp64e"),
        ("rv64em_zicsr", NO_EXTRAS, "rv64em_zmmul/lp64e"),
    )
]


@pytest.mark.skipif(shutil.which(GCC) is None, reason=f"needs {GCC} on PATH")
def test_the_compiler_has_a_multilib_for_each_rv64_core() -> None:
    """As seis bibliotecas RV64 existem e o par escolhe a certa."""
    wrong = [bad for case in RV64_CASES for bad in _probe(case)]
    check_equal(wrong, [], "\n".join(wrong))


@pytest.mark.parametrize(
    ("kind", "base", "extensions", "multilib"),
    [
        (32, "I", ["B"], "rv32i_zba_zbb_zbs/ilp32"),
        (32, "I", ["M", "B"], "rv32im_zmmul_zba_zbb_zbs/ilp32"),
        (
            32,
            "I",
            ["M", "Zba", "Zbb", "Zbs"],
            "rv32im_zmmul_zba_zbb_zbs/ilp32",
        ),
        (32, "I", ["Zmmul", "B"], "rv32i_zmmul_zba_zbb_zbs/ilp32"),
        (32, "E", ["B"], "rv32e_zba_zbb_zbs/ilp32e"),
        (32, "E", ["M", "B"], "rv32em_zmmul_zba_zbb_zbs/ilp32e"),
        (64, "I", ["M", "B"], "rv64im_zmmul_zba_zbb_zbs/lp64"),
        (
            32,
            "I",
            ["M", "B", "Zbc", "Zbkb", "Zbkx"],
            "rv32im_zmmul_zba_zbb_zbs/ilp32",
        ),
        (32, "I", ["Zbb"], "."),
        (32, "I", ["M", "Zba", "Zbb"], "rv32im_zmmul/ilp32"),
        (32, "I", ["Zbkb", "Zbkc", "Zbkx"], "."),
    ],
)
def test_the_letter_b_picks_the_library_with_zba_zbb_zbs(
    kind: int, base: str, extensions: list[str], multilib: str
) -> None:
    """Só as três extensões de B juntas mudam o multilib."""
    core = {"xlen": kind, "base": base, "extensions": extensions}
    check_equal(multilib_of(core), multilib)
