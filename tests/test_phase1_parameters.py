"""Extensões, perfis e parâmetros de depuração e trace da fase 1."""

from pathlib import Path
from typing import Any

import pytest
import yaml
from support import (
    unaligned,
    write_de0cv,
    write_full_matrix,
)

from riscv_tools.config_package.config_pkg import render_variant
from riscv_tools.core_map.march import march_of, multilib_of
from riscv_tools.extensions import TABLE
from riscv_tools.extensions.combine import canonical
from riscv_tools.extensions.parameters import (
    assert_lines,
    check_values,
    declaration_lines,
    load_parameter_rules,
    load_parameters,
)
from riscv_tools.memory_map.core import load_platform

# Largura de linha que o estilo de VHDL aceita.
_VHDL_COLUMNS = 120
_TRACE = {"DBG_TRACE": "true"}
_NTRACE = _TRACE | {"DBG_TRACE_FORMAT": "NTRACE"}


def _render(
    root: Path,
    core: dict[str, Any],
    overrides: dict[str, bool | int | str] | None = None,
) -> str:
    """O `config_pkg` da DE0-CV com as chaves de `core` trocadas."""
    path = write_de0cv(root, core)
    write_full_matrix(root / "Core/profiles/matrix.yaml")
    return render_variant(load_platform(path), path, root, overrides)


def _core(*extensions: str) -> dict[str, Any]:
    """Um bloco `core` RV32I com as extensões."""
    return {"xlen": 32, "base": "I", "extensions": list(extensions)}


def _problem(values: dict[str, str], target: str = "") -> str:
    """Confere os valores com a tabela."""
    return check_values(
        TABLE.parameters, TABLE.parameter_rules, values, target
    )


@pytest.mark.parametrize("name", ["Zilsd", "Zclsd", "Smepmp"])
def test_the_pair_and_smepmp_rows_are_offered(name: str) -> None:
    """Com hardware no Core, a plataforma pode ligar cada uma."""
    offered = (*TABLE.matrix_names(), *TABLE.extra_names())
    assert name in offered, f"{name} is offered"


def test_the_pairs_keep_the_matrix_order_of_the_core() -> None:
    """A matriz do Core lista o par entre o Zcmop e o Zce."""
    names = TABLE.matrix_names()
    start = names.index("Zcmop")
    assert names[start : start + 4] == ("Zcmop", "Zilsd", "Zclsd", "Zce")


def test_c_is_another_name_of_zca() -> None:
    """A letra C dá o `-march` e a biblioteca do Zca."""
    assert march_of(_core("C")) == march_of(_core("Zca"))
    assert multilib_of(_core("C")) == multilib_of(_core("Zca"))
    assert canonical(["C"]) == ["C", "Zca"]
    assert canonical(["C", "Zcb"]) == ["C", "Zcb"]


def test_c_turns_zca_on_in_the_package(tmp_path: Path) -> None:
    """O pacote liga as duas e confere a dependência."""
    text = _render(tmp_path, {"extensions": ["C", "Zicsr", "Interrupts"]})
    assert unaligned(
        "constant ISA_C             : boolean := true;"
    ) in unaligned(text)
    assert unaligned(
        "constant ISA_ZCA           : boolean := true;"
    ) in unaligned(text)
    assert unaligned("assert not ISA_C or ISA_ZCA") in unaligned(text)


@pytest.mark.parametrize(
    ("name", "spelled"),
    [("Zilsd", "_zilsd"), ("Zclsd", "_zclsd"), ("Ztso", "_ztso")],
)
def test_the_new_extensions_reach_the_march(name: str, spelled: str) -> None:
    """Cada uma entra no `-march` pelo nome."""
    assert spelled in march_of(_core(name))


def test_zclsd_takes_the_compressed_library() -> None:
    """O Zclsd liga o Zca, que escolhe a biblioteca."""
    assert march_of(_core("Zclsd")) == "rv32i_zclsd"
    assert "_zca" in multilib_of(_core("Zclsd"))


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"ISA_ZILSD": "true"}, ""),
        ({"ISA_ZILSD": "true", "RV64": "true"}, "ISA_ZILSD so existe"),
        ({"ISA_ZCLSD": "true", "RV64": "true"}, "ISA_ZCLSD so existe"),
        ({"ISA_SMEPMP": "true"}, "ISA_SMEPMP exige"),
        (
            {
                "ISA_SMEPMP": "true",
                "PRIV_PMP_ENTRIES": "16",
                "ISA_ZICSR": "true",
            },
            "",
        ),
        ({"ISA_SDTRIG": "true"}, "ISA_SDTRIG exige DBG_TRIGGERS"),
        ({"ISA_SDTRIG": "true", "DBG_TRIGGERS": "8"}, ""),
        ({"DBG_TRIGGERS": "4"}, "exige ISA_SDTRIG"),
        ({"DBG_TRIGGERS": "9", "ISA_SDTRIG": "true"}, "accepts"),
        ({"DBG_MODULE": "TRUE"}, "DBG_MODULE exige ISA_SDEXT"),
        ({"DBG_MODULE": "true", "ISA_SDEXT": "true"}, ""),
        ({"DBG_MODULE": "yes"}, "DBG_MODULE accepts"),
        ({"DBG_JTAG": "PINS"}, "exige DBG_MODULE"),
        (_TRACE, ""),
        ({"DBG_TRACE_FORMAT": "NTRACE"}, "exige DBG_TRACE"),
        ({"DBG_TRACE_RAM_KB": "8"}, "exige DBG_TRACE"),
        ({"DBG_TRACE_DATA": "true"}, "exige DBG_TRACE"),
        ({"DBG_TRACE_CONNECTOR": "MIPI20"}, "exige DBG_TRACE"),
        (_TRACE | {"DBG_TRACE_RAM_KB": "0"}, "destino RAM"),
        (_TRACE | {"DBG_TRACE_RAM_KB": "3"}, "DBG_TRACE_RAM_KB accepts"),
        (
            _TRACE | {"DBG_TRACE_RAM_KB": "0", "DBG_TRACE_SINK": "ATB"},
            "",
        ),
        (_TRACE | {"DBG_TRACE_SINK": "SMEM"}, "has no hardware yet"),
        # Largura 0 é o modo serial do PIB.
        (_TRACE | {"DBG_TRACE_SINK": "PIB"}, ""),
        (
            _TRACE | {"DBG_TRACE_SINK": "PIB", "DBG_TRACE_PIB_WIDTH": "4"},
            "",
        ),
        (_TRACE | {"DBG_TRACE_PIB_WIDTH": "8"}, "MICTOR38"),
        (
            _TRACE
            | {
                "DBG_TRACE_PIB_WIDTH": "16",
                "DBG_TRACE_CONNECTOR": "MICTOR38",
            },
            "",
        ),
        (_TRACE | {"DBG_TRACE_RETURN_MODE": "FULL"}, "RETURN_STACK maior"),
        (
            _NTRACE
            | {
                "DBG_TRACE_RETURN_MODE": "FULL",
                "DBG_TRACE_RETURN_STACK": "6",
            },
            "ate 5",
        ),
        (
            _NTRACE
            | {
                "DBG_TRACE_RETURN_MODE": "FULL",
                "DBG_TRACE_RETURN_STACK": "5",
            },
            "",
        ),
        (_TRACE | {"DBG_TRACE_RETURN_STACK": "1"}, "diferente de NONE"),
        (_NTRACE | {"DBG_TRACE_RETURN_STACK": "7"}, "diferente de NONE"),
        (_NTRACE | {"DBG_TRACE_BPRED_BITS": "1"}, "FORMAT ETRACE"),
        (_NTRACE | {"DBG_TRACE_JTC_BITS": "1"}, "FORMAT ETRACE"),
        (_NTRACE | {"DBG_TRACE_DATA": "true"}, "FORMAT ETRACE"),
        (_NTRACE | {"DBG_TRACE_NTRACE_MODE": "HTM"}, ""),
        (_TRACE | {"DBG_TRACE_NTRACE_MODE": "HTM"}, "FORMAT NTRACE"),
    ],
)
def test_the_debug_rules(values: dict[str, str], message: str) -> None:
    """O Tools recusa o que o `check_config` recusaria."""
    found = _problem(values)
    assert bool(found) == bool(message)
    assert message in found


@pytest.mark.parametrize(
    ("target", "refused"), [("asic", True), ("fpga", False), ("", False)]
)
def test_the_virtual_jtag_is_not_for_asic(target: str, refused: bool) -> None:
    """O transporte virtual usa primitiva de FPGA."""
    values = {"DBG_JTAG": "VIRTUAL", "DBG_MODULE": "true", "ISA_SDEXT": "true"}
    assert ("ASIC" in _problem(values, target)) == refused


def test_the_package_declares_the_debug_parameters(tmp_path: Path) -> None:
    """As constantes saem no padrão, com o tipo e as regras."""
    text = _render(tmp_path, {})
    assert unaligned("constant DBG_MODULE : boolean := false;") in unaligned(
        text
    )
    assert unaligned("type dbg_jtag_t is (NONE, PINS, VIRTUAL);") in unaligned(
        text
    )
    assert unaligned("constant DBG_JTAG   : dbg_jtag_t := NONE;") in unaligned(
        text
    )
    assert unaligned("assert not DBG_MODULE or ISA_SDEXT") in unaligned(text)
    assert unaligned("assert DBG_TRACE_SINK /= SMEM") in unaligned(text)
    assert unaligned("nao serve a ASIC") not in unaligned(text)


@pytest.mark.parametrize(
    ("negated", "expected"),
    [
        (True, "assert A /= 1 or (B /= 1 and B /= 2)"),
        (False, "assert A /= 1 or B = 1 or B = 2"),
    ],
)
def test_one_need_never_mixes_or_and_and(negated: bool, expected: str) -> None:
    """O VHDL recusa `or` e `and` no mesmo nível sem parênteses."""
    raw = {
        "parameters": [
            {"name": n, "values": [0, 1, 2], "default": 0, "comment": "c"}
            for n in ("A", "B")
        ],
        "parameter_rules": [
            {
                "parameter": "A",
                "is": [1],
                "needs": {"B": {"not": [1, 2]} if negated else [1, 2]},
                "message": "regra",
            }
        ],
    }
    parameters = load_parameters(raw)
    text = assert_lines(parameters, load_parameter_rules(raw, parameters))
    assert expected in text


def test_no_line_of_the_asserts_is_too_long() -> None:
    """O estilo de VHDL limita a linha a 120 colunas."""
    text = assert_lines(TABLE.parameters, TABLE.parameter_rules)
    text += declaration_lines(TABLE.parameters, {})
    too_long = [
        line for line in text.splitlines() if len(line) > _VHDL_COLUMNS
    ]
    assert not too_long


def _platform_file(root: Path, parameters: dict[str, Any]) -> Path:
    """Escreve a DE0-CV com `core.parameters`."""
    path = write_de0cv(root, {"parameters": parameters})
    write_full_matrix(root / "Core/profiles/matrix.yaml")
    return path


def test_the_platform_describes_its_trace(tmp_path: Path) -> None:
    """A leitura aceita o trace que os decodificadores usam."""
    written = {"DBG_TRACE": True, "DBG_TRACE_BPRED_BITS": 4}
    platform = load_platform(_platform_file(tmp_path, written))
    assert platform["core_parameters"] == {
        "DBG_TRACE": "True",
        "DBG_TRACE_BPRED_BITS": "4",
    }


@pytest.mark.parametrize(
    ("parameters", "message"),
    [
        ({"DBG_TRACE_DATA": True}, "exige DBG_TRACE"),
        ({"DBG_TRACE": "yes"}, "DBG_TRACE accepts"),
        (
            {"DBG_TRACE": True, "DBG_TRACE_PIB_WIDTH": 8},
            "MICTOR38",
        ),
        ({"DBG_TRACE": True, "DBG_TRACE_SINK": "SMEM"}, "has no hardware"),
    ],
)
def test_a_bad_trace_is_refused_on_load(
    tmp_path: Path, parameters: dict[str, Any], message: str
) -> None:
    """As dependências valem sem gerar o `config_pkg`."""
    with pytest.raises(ValueError, match=message):
        load_platform(_platform_file(tmp_path, parameters))


def test_the_package_takes_the_trace(tmp_path: Path) -> None:
    """Com hardware no SoC, o `config_pkg` liga o trace."""
    path = write_de0cv(tmp_path, {"parameters": {"DBG_TRACE": True}})
    write_full_matrix(tmp_path / "Core/profiles/matrix.yaml")
    data = yaml.safe_load(path.read_text("utf-8"))
    data["peripherals"].update(
        {
            "TRACE_ENCODER": {"base": 0xE1000000, "size": "4K"},
            "TRACE_RAM": {"base": 0xE1001000, "size": "4K"},
        }
    )
    path.write_text(yaml.safe_dump(data, sort_keys=False), "utf-8")
    text = render_variant(load_platform(path), path, tmp_path, None)
    assert unaligned("constant DBG_TRACE : boolean := true;") in unaligned(
        text
    )


def test_set_checks_the_debug_parameters(tmp_path: Path) -> None:
    """Uma variante com o Debug Module pede o `Sdext`."""
    with pytest.raises(ValueError, match="DBG_MODULE exige ISA_SDEXT"):
        _render(tmp_path, {}, {"DBG_MODULE": True})


@pytest.mark.parametrize(
    ("overrides", "refused"),
    [
        ({"RV64": True, "ADDR_BITS": 57, "PRIV_PMP_ENTRIES": "16"}, True),
        ({"RV64": True, "ADDR_BITS": 56, "PRIV_PMP_ENTRIES": "16"}, False),
        ({"RV64": True, "ADDR_BITS": 57}, False),
        ({"PRIV_PMP_ENTRIES": "16", "ADDR_BITS": 32}, False),
    ],
)
def test_pmp_limits_the_address(
    tmp_path: Path, overrides: dict[str, bool | int | str], refused: bool
) -> None:
    """Com PMP o endereço tem até 34 bits em RV32 e 56 em RV64."""
    wanted = {"ISA_ZICSR": True, "PRIV_ACCESS_FAULTS": True} | overrides
    if refused:
        with pytest.raises(ValueError, match="V-A7"):
            _render(tmp_path, {}, wanted)
        return
    text = _render(tmp_path, {}, wanted)
    assert unaligned(
        "assert PRIV_PMP_ENTRIES = 0 or ADDR_BITS <= pick("
    ) in unaligned(text)


_RVI = ("M", "Zca", "Zicsr", "Zicntr", "Zihpm", "Zifencei", "Ztso")
_MC = (*_RVI, "Interrupts", "AccessFaults")
_MC200 = (*_MC, "Zba", "Zbb", "Zbs", "Zcb", "Zcmp", "Zcmt", "U")


def _enabled(names: tuple[str, ...]) -> set[str]:
    """As extensões de uma plataforma, com `Zicclsm` por padrão."""
    return {*names, "Zicclsm"}


@pytest.mark.parametrize(
    ("profile", "names", "entries"),
    [
        ("RVI20U32", _RVI, "0"),
        ("MC100-32", _MC, "16"),
        ("MC100-32", _MC, "64"),
        ("MC200-32", _MC200, "16"),
    ],
)
def test_a_complete_profile_is_accepted(
    profile: str, names: tuple[str, ...], entries: str
) -> None:
    """Cada perfil aceita exatamente o que a lista dele pede."""
    chosen = {"PRIV_PMP_ENTRIES": entries}
    found = TABLE.check_riscv_profile(
        profile, 32, "I", _enabled(names), chosen
    )
    assert found == profile


@pytest.mark.parametrize(
    ("profile", "names", "missing"),
    [
        ("MC100-32", _MC, "Ztso"),
        ("MC100-32", _MC, "AccessFaults"),
        ("MC100-32", _MC, "Interrupts"),
        ("MC200-32", _MC200, "Zcmt"),
        ("MC200-32", _MC200, "U"),
    ],
)
def test_a_profile_names_what_is_missing(
    profile: str, names: tuple[str, ...], missing: str
) -> None:
    """A recusa diz a extensão que falta."""
    enabled = _enabled(names) - {missing}
    chosen = {"PRIV_PMP_ENTRIES": "16"}
    with pytest.raises(ValueError, match=f"needs {missing}$"):
        TABLE.check_riscv_profile(profile, 32, "I", enabled, chosen)


def test_the_mc_profiles_need_the_pmp() -> None:
    """Sem PMP o MC100-32 e o MC200-32 são recusados."""
    with pytest.raises(ValueError, match="PRIV_PMP_ENTRIES 16 or 64"):
        TABLE.check_riscv_profile("MC100-32", 32, "I", _enabled(_MC))


def test_a_platform_declares_mc100(tmp_path: Path) -> None:
    """O perfil vai para o pacote com os asserts."""
    text = _render(
        tmp_path,
        {
            "riscv_profile": "mc100-32",
            "extensions": [*_MC, "Zicclsm"],
            "parameters": {"PRIV_PMP_ENTRIES": 16},
        },
    )
    assert unaligned(
        'constant ISA_PROFILE : string := "MC100-32";'
    ) in unaligned(text)
    assert unaligned('report "MC100-32 exige AccessFaults"') in unaligned(text)


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        ({"parameter": "A", "message": "vazia"}, "empty rule"),
        (
            {"parameter": "A", "needs": {"A": [9]}, "message": "fora"},
            "bad rule",
        ),
    ],
)
def test_a_bad_rule_is_refused(entry: dict[str, Any], message: str) -> None:
    """A tabela não aceita regra vazia nem valor desconhecido."""
    raw = {
        "parameters": [
            {"name": "A", "values": [0, 1], "default": 0, "comment": "a"}
        ],
        "parameter_rules": [entry],
    }
    with pytest.raises(ValueError, match=message):
        load_parameter_rules(raw, load_parameters(raw))


def test_a_planned_value_cannot_be_the_default() -> None:
    """O padrão sempre tem hardware."""
    raw = {
        "parameters": [
            {
                "name": "A",
                "values": [0, 1],
                "default": 0,
                "comment": "a",
                "planned_values": [0],
            }
        ]
    }
    with pytest.raises(ValueError, match="bad planned value"):
        load_parameters(raw)
