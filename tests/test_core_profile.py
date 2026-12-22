"""Testes do bloco `core` e do perfil que ele representa."""

from pathlib import Path
from typing import Any

import pytest
import yaml
from support import profile_matrix

from riscv_tools.core_map.core_profile import legacy_to_core, normalize
from riscv_tools.memory_map import load_platform
from riscv_tools.run_overrides import NO_OVERRIDES, RunOverrides

MATRIX = profile_matrix("rv32i", "rv32e", "rv64i")


def _load(
    root: Path,
    core: Any,
    matrix: dict[str, Any] | None = None,
    run: RunOverrides = NO_OVERRIDES,
    **changes: Any,
) -> dict[str, Any]:
    """Escreve uma plataforma com um bloco `core` e a carrega."""
    (root / "matrix.yaml").write_text(yaml.safe_dump(matrix or MATRIX))
    data = {"core": core, "profiles": "matrix.yaml"} | changes
    path = root / "platform.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False))
    return load_platform(path, run)


def _block(extensions: list[str], **changes: Any) -> dict[str, Any]:
    """Escreve um bloco de um core RV32I."""
    return {"xlen": 32, "base": "I", "extensions": extensions} | changes


def test_the_profile_is_inferred_in_the_order_of_the_matrix(
    tmp_path: Path,
) -> None:
    """A ordem e a caixa do bloco não mudam o nome."""
    platform = _load(tmp_path, _block(["zicntr", "M", "Zicclsm"]))
    assert platform["profile"] == "rv32im_zicclsm_zicntr"
    assert platform["extras"] == []
    base_e = _load(tmp_path, _block([], base="e"))
    assert base_e["profile"] == "rv32e"


def test_zicsr_beside_zicntr_is_accepted(tmp_path: Path) -> None:
    """Zicntr implica Zicsr, então o nome não a cita."""
    platform = _load(tmp_path, _block(["Zicsr", "Zicntr"]))
    assert platform["profile"] == "rv32i_zicntr"
    assert _load(tmp_path, _block(["Zicsr"]))["profile"] == "rv32i_zicsr"


def test_the_extensions_the_matrix_lacks_are_the_extras(
    tmp_path: Path,
) -> None:
    """Zihintpause, Interrupts e semelhantes continuam ligadas."""
    ext = ["Interrupts", "M", "Zicsr", "Zihintpause", "AccessFaults"]
    platform = _load(tmp_path, _block(ext))
    assert platform["profile"] == "rv32im_zicsr"
    assert platform["extras"] == ["Zihintpause", "Interrupts", "AccessFaults"]


def test_profile_replaces_only_the_part_of_the_matrix(tmp_path: Path) -> None:
    """O `--profile` mantém os extras e ignora as extensões."""
    platform = _load(
        tmp_path,
        _block(["M", "Zicsr", "Interrupts"]),
        run=RunOverrides(profile="rv32i_zicsr"),
    )
    assert platform["extras"] == ["Interrupts"]


@pytest.mark.parametrize(
    ("core", "message"),
    [
        (_block(["Zfoo"]), "unknown extension 'Zfoo'"),
        (_block(["M", "m"]), "M is listed twice"),
        (_block(["Zmmul"]), "Zmmul is not in the specification"),
        ({"xlen": 32, "isa": "I", "extensions": []}, "the key is called base"),
        ({"xlen": 16, "base": "I", "extensions": []}, "32 or 64"),
        ({"xlen": 32, "base": "X", "extensions": []}, "I or E"),
        ({"xlen": 32, "base": "I"}, "core.extensions is required"),
        (_block([], other=1), "unknown keys"),
        ({"type": 32, "base": "I", "extensions": []}, "is called xlen"),
        ("rv32i", "must be a mapping"),
    ],
)
def test_an_invalid_block_is_an_error(
    tmp_path: Path, core: Any, message: str
) -> None:
    """Cada erro tem sua própria mensagem."""
    with pytest.raises(ValueError, match=message):
        _load(tmp_path, core)


def test_a_64_bit_core_needs_an_rv64_base(tmp_path: Path) -> None:
    """O `xlen: 64` sem base rv64 na matriz é um erro."""
    with pytest.raises(ValueError, match="needs a base rv64i"):
        _load(tmp_path, _block(["M"], xlen=64), profile_matrix("rv32i"))
    assert _load(tmp_path, _block([], xlen=64))["profile"] == "rv64i"


def test_the_matrix_can_refuse_a_combination(tmp_path: Path) -> None:
    """M com Zmmul é recusado pela exclusão da matriz."""
    matrix = profile_matrix("rv32i")
    matrix["extensions"].append({"name": "Zmmul", "config_key": "ISA_ZMMUL"})
    matrix["mutually_exclusive"].append(["M", "Zmmul"])
    with pytest.raises(ValueError, match="refuses rv32i with M, Zmmul"):
        _load(tmp_path, _block(["M", "Zmmul"]), matrix)


@pytest.mark.parametrize("key", ["profile", "extras"])
def test_profile_and_extras_are_refused_with_the_migration(
    tmp_path: Path, key: str
) -> None:
    """A mensagem diz qual bloco os substitui."""
    value: Any = "rv32em_zicntr" if key == "profile" else ["Interrupts"]
    with pytest.raises(ValueError, match="no longer accepted") as error:
        _load(tmp_path, _block([]), **{key: value})
    assert "becomes `core` with xlen 32, base" in str(error.value)


def test_the_migration_names_the_base_and_the_extensions(
    tmp_path: Path,
) -> None:
    """O `rv32e` vira a base E."""
    path = tmp_path / "platform.yaml"
    path.write_text("profile: rv32em_zicntr_zihpm\nextras: [Interrupts]\n")
    with pytest.raises(ValueError, match="no longer accepted") as error:
        load_platform(path)
    assert (
        "xlen 32, base E and extensions M, Zicntr, Zihpm, Interrupts"
        in str(error.value)
    )


def test_legacy_to_core_writes_the_block() -> None:
    """Um nome de perfil e os extras dão o bloco."""
    assert legacy_to_core("rv64im_zicsr", ["Interrupts"]) == (
        {
            "xlen": 64,
            "base": "I",
            "extensions": ["M", "Zicsr", "Interrupts"],
        }
    )
    with pytest.raises(ValueError, match="must start with"):
        legacy_to_core("arm", [])


def test_without_a_matrix_the_name_follows_the_order_of_the_core() -> None:
    """Uma plataforma sem `profiles` ainda recebe um nome."""
    data: dict[str, Any] = {"core": _block(["Zifencei", "Zicntr", "M"])}
    normalize(data, Path("platform.yaml"))
    assert data["profile"] == "rv32im_zicntr_zifencei"
