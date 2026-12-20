"""Testes do schema e das regras semânticas de um componente."""

from pathlib import Path

import pytest
from support import check, check_equal, check_in

from riscv_tools.ipxact.component import Source, build, serialize
from riscv_tools.ipxact.model import Entity, Generic, Port
from riscv_tools.ipxact.schema import schema_errors
from riscv_tools.ipxact.semantic import check_component
from riscv_tools.ipxact.vlnv import Vlnv

ENTITY = Entity(
    "demo",
    "src/demo.vhd",
    (
        Generic("width", "positive", "8", "Largura.", 1, 64),
        Generic("depth", "natural", "(width * 2)", "Profundidade.", 0),
    ),
    (
        Port(
            "i_clk", "in", "std_logic", (), "Clock.", "ieee.std_logic_1164.all"
        ),
        Port(
            "o_d",
            "out",
            "std_logic_vector",
            (("(width - 1)", "0"),),
            "Dado.",
            "ieee.std_logic_1164.all",
        ),
    ),
    "Bloco de teste",
)
SOURCE = Source(
    Vlnv("insper.edu.br", "demo", "demo", "1.0.0"),
    "blocks",
    ("src/demo.vhd",),
    ("base",),
)


def _write(tmp_path: Path, mutate: tuple[str, str] | None = None) -> Path:
    """Grava o componente de exemplo, trocando um texto se pedido."""
    text = serialize(build(ENTITY, SOURCE))
    if mutate is not None:
        check_in(mutate[0], text)
        text = text.replace(*mutate)
    path = tmp_path / "demo.1.0.0.component.xml"
    path.write_text(text)
    return path


def test_valid_component(tmp_path: Path) -> None:
    """O documento gerado não fere regra alguma."""
    path = _write(tmp_path)
    check_equal(schema_errors(path), [])
    check_equal(check_component(path), [])


def test_schema_rejects_a_direction(tmp_path: Path) -> None:
    """O schema recusa uma direção que não é um dos valores dele."""
    path = _write(
        tmp_path, ("<ipxact:direction>in", "<ipxact:direction>sideways")
    )
    check(schema_errors(path))


@pytest.mark.parametrize(
    ("mutate", "rule"),
    [
        (("(width - 1)", "(missing - 1)"), "SCR 5.18"),
        (("(width - 1)", "(width -"), "SCR 5.17"),
        (("(width - 1)", "(width - 99)"), "C.7.11"),
        (("<ipxact:viewRef>rtl", "<ipxact:viewRef>other"), "C.29.2"),
        (("<ipxact:value>8<", "<ipxact:value>(depth + 1)<"), "SCR 5.19"),
        (("<ipxact:value>8<", "<ipxact:value>100<"), "SCR 5.13"),
        (('parameterId="width" ', ""), "SCR 5.2"),
    ],
)
def test_semantic_rules(
    tmp_path: Path, mutate: tuple[str, str], rule: str
) -> None:
    """Cada regra que o módulo confere se nomeia quando quebrada."""
    found = " ".join(check_component(_write(tmp_path, mutate)))
    check_in(rule, found)


def test_module_parameter_used_outside(tmp_path: Path) -> None:
    """Um parâmetro de módulo citado fora da instanciação é recusado."""
    text = serialize(build(ENTITY, SOURCE)).replace(
        '<ipxact:moduleParameter usageType="typed" dataType="positive">',
        '<ipxact:moduleParameter parameterId="mp" usageType="typed"'
        ' dataType="positive">',
        1,
    )
    path = tmp_path / "demo.1.0.0.component.xml"
    path.write_text(text.replace("(width - 1)", "(mp - 1)", 1))
    check_in("SCR 5.14", " ".join(check_component(path)))


def test_root_must_be_a_document(tmp_path: Path) -> None:
    """O elemento do documento tem de ser um dos tipos permitidos."""
    path = tmp_path / "x.xml"
    path.write_text("<root/>")
    check_in("SCR 1.10", " ".join(check_component(path)))


def test_a_reference_to_a_value_the_user_sets_is_not_an_error(
    tmp_path: Path,
) -> None:
    """Um parâmetro sem padrão não é de tipo errado."""
    path = _write(
        tmp_path, ("<ipxact:value>8</ipxact:value>", "<ipxact:value/>")
    )
    check_equal(check_component(path), [])


def _typed(tmp_path: Path, kind: str, value: str, vectors: str = "") -> str:
    """Confere o componente com `depth` deste tipo e valor."""
    text = serialize(build(ENTITY, SOURCE))
    head, _, tail = text.partition('parameterId="depth"')
    tail = tail.replace('type="int"', f'type="{kind}"', 1)
    tail = tail.replace(' minimum="0"', "", 1)
    tail = tail.replace(
        "<ipxact:value>(width * 2)</ipxact:value>",
        f"{vectors}<ipxact:value>{value}</ipxact:value>",
        1,
    )
    path = tmp_path / "demo.1.0.0.component.xml"
    path.write_text(f'{head}parameterId="depth"{tail}')
    return " ".join(check_component(path))


def _vector(left: str) -> str:
    """Escreve os `vectors` de um parâmetro de `left` até 0."""
    return (
        "<ipxact:vectors><ipxact:vector><ipxact:left>"
        f"{left}</ipxact:left><ipxact:right>0</ipxact:right>"
        "</ipxact:vector></ipxact:vectors>"
    )


@pytest.mark.parametrize(
    ("kind", "value", "vectors"),
    [
        ("bit", "42", ""),
        ("bit", "-1", ""),
        ("bit", "256", _vector("7")),
        ("bit", "256", _vector("(width - 1)")),
        ("byte", "128", ""),
        ("shortint", "-32769", ""),
        ("int", "4294967296", ""),
        ("longint", "18446744073709551616", ""),
    ],
)
def test_a_value_that_does_not_fit_its_type(
    tmp_path: Path, kind: str, value: str, vectors: str
) -> None:
    """A SCR 5.16 compara o valor com a faixa do tipo."""
    check_in("SCR 5.16", _typed(tmp_path, kind, value, vectors))


@pytest.mark.parametrize(
    ("kind", "value", "vectors"),
    [
        ("bit", "1", ""),
        ("bit", "8'hFF", _vector("7")),
        ("bit", "4294967295", _vector("31")),
        ("byte", "-128", ""),
        ("int", "-2147483648", ""),
    ],
)
def test_a_value_that_fits_its_type(
    tmp_path: Path, kind: str, value: str, vectors: str
) -> None:
    """Os limites de cada tipo estão dentro dele."""
    check_equal(_typed(tmp_path, kind, value, vectors), "")


def _module_parameters(tmp_path: Path, mutate: tuple[str, str]) -> str:
    """Confere o componente com o parâmetro `mp` e um texto trocado."""
    text = serialize(build(ENTITY, SOURCE)).replace(
        '<ipxact:moduleParameter usageType="typed" dataType="positive">',
        '<ipxact:moduleParameter parameterId="mp" usageType="typed"'
        ' dataType="positive">',
        1,
    )
    check_in(mutate[0], text)
    path = tmp_path / "demo.1.0.0.component.xml"
    path.write_text(text.replace(*mutate, 1))
    return " ".join(check_component(path))


@pytest.mark.parametrize("text", ["Dado.", "Clock."])
def test_a_text_that_names_a_module_parameter_is_not_a_use(
    tmp_path: Path, text: str
) -> None:
    """Só elementos que guardam expressões podem usar um parâmetro."""
    mutate = (f">{text}<", ">mp of the block<")
    check_equal(_module_parameters(tmp_path, mutate), "")


def test_a_module_parameter_of_another_instantiation(tmp_path: Path) -> None:
    """Uma instanciação não pode citar o parâmetro de outra."""
    other = (
        "<ipxact:componentInstantiation>"
        "<ipxact:name>other</ipxact:name>"
        "<ipxact:moduleParameters><ipxact:moduleParameter>"
        "<ipxact:name>n</ipxact:name><ipxact:value>mp</ipxact:value>"
        "</ipxact:moduleParameter></ipxact:moduleParameters>"
        "</ipxact:componentInstantiation>"
    )
    end = "</ipxact:componentInstantiation>"
    found = _module_parameters(tmp_path, (end, end + other))
    check_in("SCR 5.14", found)
