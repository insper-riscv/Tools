"""Lê entidades de arquivos VHDL na árvore sintática que o GHDL gera.

`ghdl --file-to-xml` grava a árvore sintática abstrata dos arquivos
analisados, com os nomes já resolvidos para as suas declarações. Os
arquivos dos quais eles dependem precisam ser analisados antes, na ordem
em que o manifesto `provides` os lista.
"""

import re
from collections.abc import Sequence
from pathlib import Path
from typing import NamedTuple
from xml.etree.ElementTree import Element

from defusedxml import ElementTree

from riscv_tools.ipxact.expression import (
    Context,
    Index,
    refuse,
    render,
    target,
)
from riscv_tools.ipxact.model import Entity, ExtractError, Generic, Port
from riscv_tools.process import NO_LIMIT, run_tool

STD = "--std=08"
DIRECTIONS = {"in": "in", "out": "out", "inout": "inout"}
WIRE_TYPES = frozenset(
    {
        "std_logic",
        "std_ulogic",
        "std_logic_vector",
        "std_ulogic_vector",
        "unsigned",
        "signed",
        "bit",
        "bit_vector",
    }
)
GENERIC_TYPES = frozenset(
    {"natural", "integer", "positive", "boolean", "string"}
)
IMPLIED_MINIMUM = {"natural": 0, "positive": 1}
# As colunas do GHDL contam a tabulação até a próxima parada.
TAB_STOP = 8
GENERIC_BIT_TYPES = frozenset({"std_logic", "std_logic_vector"})
PACKAGE_LIBRARIES = {
    "std_logic_1164": "ieee",
    "numeric_std": "ieee",
    "standard": "std",
}


def analyze(files: Sequence[Path], workdir: Path) -> None:
    """Analisa os arquivos, em ordem, em uma biblioteca do GHDL.

    Parameters
    ----------
    files : sequence of Path
        Os arquivos, com as dependências primeiro.
    workdir : Path
        A pasta que recebe a biblioteca.

    Raises
    ------
    ExtractError
        Se o GHDL rejeita um arquivo, e um aviso conta como rejeição.
    """
    command = ["ghdl", "-a", STD, f"--workdir={workdir}", "-Werror"]
    command.extend(str(path) for path in files)
    done = run_tool(
        command, capture_output=True, text=True, check=False, timeout=NO_LIMIT
    )
    if done.returncode != 0:
        raise ExtractError(f"ghdl -a failed: {done.stderr.strip()}")


def dump(files: Sequence[Path], workdir: Path) -> Element:
    """Exporta a árvore sintática dos arquivos analisados.

    Parameters
    ----------
    files : sequence of Path
        Os arquivos cujas unidades são desejadas.
    workdir : Path
        A biblioteca em que os arquivos foram analisados.

    Returns
    -------
    Element
        A raiz da árvore exportada.

    Raises
    ------
    ExtractError
        Se o GHDL não consegue exportar.
    """
    command = ["ghdl", "--file-to-xml", STD, f"--workdir={workdir}"]
    command.extend(str(path) for path in files)
    done = run_tool(
        command, capture_output=True, text=True, check=False, timeout=NO_LIMIT
    )
    if done.returncode != 0:
        raise ExtractError(f"ghdl --file-to-xml failed: {done.stderr}")
    return ElementTree.fromstring(done.stdout)


def tree_index(root: Element) -> Index:
    """Indexa elementos da árvore por `id` e os corpos por declaração.

    Parameters
    ----------
    root : Element
        A árvore que `dump` devolveu.

    Returns
    -------
    dict of str to Element
        Cada elemento que tem um `id`. O corpo de uma função também fica
        sob `body:<id da sua declaração>`, porque a declaração de uma
        função de package não aponta para o corpo.
    """
    index: Index = {}
    for node in root.iter():
        if node.get("id"):
            index[node.get("id", "")] = node
        if node.get("kind") == "function_body":
            spec = node.find("subprogram_specification")
            if spec is not None:
                index[f"body:{spec.get('ref', '')}"] = node
    return index


def _comment_above(lines: list[str], line: int) -> str:
    """Junta as linhas de comentário logo acima de uma declaração."""
    found: list[str] = []
    cursor = line - 2
    while cursor >= 0 and lines[cursor].strip().startswith("--"):
        found.append(lines[cursor].strip().lstrip("-").strip())
        cursor -= 1
    return " ".join(reversed(found)).strip()


def _summary(lines: list[str]) -> str:
    """Dá a primeira linha com texto das 12 primeiras do arquivo."""
    for text in lines[:12]:
        body = text.strip().lstrip("-").strip()
        if body and set(body) != {"="}:
            return body
    return ""


def _limits(ctx: Context, constraint: Element) -> tuple[str, str]:
    """Traduz os dois limites de uma restrição de range."""
    if constraint.get("kind") != "range_expression":
        raise refuse(constraint, "range given by an attribute or a name")
    left = constraint.find("left_limit_expr")
    right = constraint.find("right_limit_expr")
    if left is None or right is None:
        raise refuse(constraint, "range limits that are not expressions")
    return render(ctx, left).text, render(ctx, right).text


def _vectors(ctx: Context, array: Element) -> tuple[tuple[str, str], ...]:
    """Traduz as restrições de índice de um array e dos elementos."""
    found: list[tuple[str, str]] = []
    listing = array.find("index_constraint_list")
    for dimension in [] if listing is None else list(listing):
        constraint = dimension.find("range_constraint")
        if constraint is None:
            raise refuse(dimension, "index constraint without a range")
        found.append(_limits(ctx, constraint))
    element = array.find("array_element_constraint")
    if element is not None:
        found.extend(_vectors(ctx, element))
    return tuple(found)


def _is_wire_array(ctx: Context, decl: Element) -> bool:
    """Diz se um tipo é um array de um tipo wire."""
    definition = decl.find("type_definition")
    if definition is None or definition.get("kind") != "array_type_definition":
        return False
    element = definition.find("element_subtype_indication")
    if element is None:
        return False
    inner = target(ctx, element, "named_entity")
    return inner is not None and (
        inner.get("identifier", "").lower() in WIRE_TYPES
    )


def package_of(ctx: Context, decl: Element) -> str:
    """Nomeia o package que declara um tipo (`library.pkg.all`)."""
    parent = decl.find("parent")
    unit = None if parent is None else ctx.nodes.get(parent.get("ref", ""))
    if unit is None or unit.get("kind") != "package_declaration":
        return ""
    package = unit.get("identifier", "").lower()
    return f"{PACKAGE_LIBRARIES.get(package, 'work')}.{package}.all"


def resolve_type(
    ctx: Context, indication: Element
) -> tuple[str, tuple[tuple[str, str], ...], str]:
    """Resolve uma subtype indication em um type mark e os seus vetores.

    Parameters
    ----------
    ctx : Context
        O índice da árvore e a entidade.
    indication : Element
        A subtype indication de uma porta ou de um generic.

    Returns
    -------
    tuple of (str, tuple of (str, str), str)
        O type mark, os limites de cada dimensão e o package que declara
        o tipo.

    Raises
    ------
    ExtractError
        Se o tipo não é um dos que a conversão cobre.
    """
    kind = indication.get("kind", "")
    if kind in ("array_subtype_definition", "integer_subtype_definition"):
        mark = indication.find("subtype_type_mark")
        if mark is None:
            raise refuse(indication, f"{kind} without a type mark")
        name, inner, package = resolve_type(ctx, mark)
        return name, _vectors(ctx, indication) or inner, package
    decl = target(ctx, indication, "named_entity")
    if kind not in ("simple_name", "selected_name") or decl is None:
        raise refuse(indication, f"subtype indication of kind {kind}")
    return _named_type(ctx, indication, decl)


def _named_type(
    ctx: Context, indication: Element, decl: Element
) -> tuple[str, tuple[tuple[str, str], ...], str]:
    """Resolve um nome de tipo ou subtype no seu type mark."""
    name = decl.get("identifier", "").lower()
    known = name in WIRE_TYPES | GENERIC_TYPES or _is_wire_array(ctx, decl)
    if decl.get("kind") == "subtype_declaration" and not known:
        inner_node = decl.find("subtype_indication")
        if inner_node is None:
            raise refuse(indication, "subtype without an indication")
        return resolve_type(ctx, inner_node)
    if not known and decl.get("kind") == "type_declaration":
        raise refuse(indication, f"type {name} is not a wire or array type")
    return name, (), package_of(ctx, decl)


class _Record(NamedTuple):
    """Um tipo record por trás de uma subtype indication."""

    name: str
    package: str
    definition: Element
    vectors: tuple[tuple[str, str], ...]


def _record_of(ctx: Context, indication: Element) -> _Record | None:
    """Acha o record que uma subtype indication cita, ou um array dele.

    Parameters
    ----------
    ctx : Context
        O índice da árvore e a entidade.
    indication : Element
        A subtype indication de uma porta ou de um campo de record.

    Returns
    -------
    _Record or None
        None quando o tipo não é um record nem um array de records.
    """
    if indication.get("kind") == "array_subtype_definition":
        return _constrained(ctx, indication)
    decl = target(ctx, indication, "named_entity")
    return None if decl is None else _declared(ctx, decl)


def _constrained(ctx: Context, indication: Element) -> _Record | None:
    """Dá o record de um array subtype, com os limites de índice.

    Os limites escritos aqui são os de fora, e os que o tipo já traz são
    os dos elementos.
    """
    mark = indication.find("subtype_type_mark")
    found = None if mark is None else _record_of(ctx, mark)
    if found is None:
        return None
    outer = _vectors(ctx, indication)
    return found._replace(vectors=(*outer, *found.vectors))


def _declared(ctx: Context, decl: Element) -> _Record | None:
    """Dá o record que uma declaração de tipo ou subtype representa."""
    if decl.get("kind") == "subtype_declaration":
        inner = decl.find("subtype_indication")
        return None if inner is None else _record_of(ctx, inner)
    definition = decl.find("type_definition")
    if definition is None:
        return None
    name = decl.get("identifier", "").lower()
    if definition.get("kind") == "record_type_definition":
        return _Record(name, package_of(ctx, decl), definition, ())
    element = definition.find("element_subtype_indication")
    found = None if element is None else _record_of(ctx, element)
    if found is None:
        return None
    package = package_of(ctx, decl)
    return _Record(name, package, found.definition, found.vectors)


def _fields(ctx: Context, record: _Record) -> tuple[Port, ...]:
    """Lê os campos de um record, incluídos os records aninhados.

    Um campo de uma lista de identificadores (`a, b : std_logic`) recebe
    o tipo do primeiro, que é o único em que o GHDL o escreve.
    """
    found: list[Port] = []
    indication: Element | None = None
    listing = record.definition.find("elements_declaration_list")
    for node in [] if listing is None else list(listing):
        written = node.find("subtype_indication")
        indication = indication if written is None else written
        if indication is None:
            raise refuse(node, f"field {node.get('identifier')} without type")
        found.append(_field(ctx, node, indication))
    return tuple(found)


def _field(ctx: Context, node: Element, indication: Element) -> Port:
    """Lê um campo de um record."""
    name = node.get("identifier", "")
    nested = _record_of(ctx, indication)
    if nested is not None:
        return Port(
            name,
            "",
            nested.name,
            nested.vectors,
            "",
            nested.package,
            _fields(ctx, nested),
        )
    type_name, vectors, package = resolve_type(ctx, indication)
    if type_name not in WIRE_TYPES and not package.startswith("work."):
        raise refuse(node, f"field {name} of type {type_name}")
    return Port(name, "", type_name, vectors, "", package)


def _bounds(
    ctx: Context, indication: Element
) -> tuple[int | None, int | None]:
    """Lê os limites numéricos de um subtype inteiro restrito."""
    if indication.get("kind") != "integer_subtype_definition":
        return None, None
    constraint = indication.find("range_constraint")
    if constraint is None:
        return None, None
    left, right = _limits(ctx, constraint)
    return _number(left), _number(right)


def _number(text: str) -> int | None:
    """Lê como número um limite convertido, quando ele é um."""
    try:
        return int(text)
    except ValueError:
        return None


def _literal(lines: list[str], node: Element) -> tuple[str, str]:
    """Lê um literal de string ou de bit-string no lugar dele no fonte.

    Parameters
    ----------
    lines : list of str
        As linhas do fonte.
    node : Element
        O nó do literal, para o qual o GHDL dá a linha e a coluna.

    Returns
    -------
    tuple of (str, str)
        O prefixo de base (`x`, `b`, `o` ou vazio) e os dígitos.
    """
    row = int(node.get("line", "1")) - 1
    column = int(node.get("col", "1")) - 1
    text = lines[row].expandtabs(TAB_STOP)[column:]
    match = re.match(r'([xXbBoO]?)"([^"]*)"', text)
    if match is None:
        raise refuse(node, "string literal not found in the source")
    return match.group(1).lower(), match.group(2)


def _source_text(lines: list[str], node: Element) -> str:
    """Lê o texto de um generic do tipo string."""
    return _literal(lines, node)[1]


def _sized(lines: list[str], node: Element) -> str:
    """Escreve um literal bit-string do fonte com o tamanho."""
    base, digits = _literal(lines, node)
    bits = {"x": 4, "o": 3}.get(base, 1)
    letter = {"x": "h", "o": "o"}.get(base, "b")
    # O sublinhado só separa os dígitos e não conta na largura.
    width = len(digits.replace("_", "")) * bits
    return f"{width}'{letter}{digits}"


def _bits(node: Element, lines: list[str], widths: list[int]) -> str:
    """Traduz o padrão de um generic vetor de bits em literal."""
    kind = node.get("kind")
    if kind == "string_literal8":
        return _sized(lines, node)
    chain = node.find("association_choices_chain")
    only = None if chain is None else list(chain)
    if kind == "aggregate" and only is not None and len(only) == 1:
        fill = only[0].find("associated_expr")
        if (
            widths
            and only[0].get("kind") == "choice_by_others"
            and fill is not None
            and fill.get("identifier") in ("'0'", "'1'")
        ):
            return f"{widths[0]}'b{fill.get('identifier', '')[1] * widths[0]}"
    raise refuse(node, "bit vector default that is not a literal or others")


def _default(
    ctx: Context,
    lines: list[str],
    node: Element,
    widths: list[int] | None,
) -> str:
    """Traduz o valor padrão de um generic.

    `widths` é None para um generic que não é vetor de bits, e é vazio
    quando a largura do vetor depende de outro generic.
    """
    kind = node.get("kind")
    if kind == "string_literal8" and widths is None:
        return _source_text(lines, node)
    if kind == "character_literal":
        return f"1'b{node.get('identifier', '')[1]}"
    if widths is not None:
        return _bits(node, lines, widths)
    return render(ctx, node).text


def _generic(ctx: Context, lines: list[str], node: Element) -> Generic:
    """Lê um generic."""
    name = node.get("identifier", "")
    indication = node.find("subtype_indication")
    default = node.find("default_value")
    if indication is None:
        raise refuse(node, f"generic {name} without a type")
    type_name, vectors, _ = resolve_type(ctx, indication)
    if type_name not in GENERIC_TYPES | GENERIC_BIT_TYPES:
        raise refuse(node, f"generic {name} of type {type_name}")
    widths = [
        abs(left - right) + 1
        for left, right in ((_number(a), _number(b)) for a, b in vectors)
        if left is not None and right is not None
    ]
    minimum, maximum = _bounds(ctx, indication)
    minimum = IMPLIED_MINIMUM.get(type_name) if minimum is None else minimum
    text = None
    if default is not None:
        vector = type_name in GENERIC_BIT_TYPES and bool(vectors)
        text = _default(ctx, lines, default, widths if vector else None)
    line = int(node.get("line", "0"))
    return Generic(
        name,
        type_name,
        text,
        _comment_above(lines, line),
        minimum,
        maximum,
        vectors,
    )


def _port(ctx: Context, lines: list[str], node: Element) -> Port:
    """Lê uma porta."""
    name = node.get("identifier", "")
    mode = node.get("mode", "")
    indication = node.find("subtype_indication")
    if mode not in DIRECTIONS or indication is None:
        raise refuse(node, f"port {name} of mode {mode}")
    record = _record_of(ctx, indication)
    if record is not None:
        return Port(
            name,
            DIRECTIONS[mode],
            record.name,
            record.vectors,
            _comment_above(lines, int(node.get("line", "0"))),
            record.package,
            _fields(ctx, record),
        )
    type_name, vectors, package = resolve_type(ctx, indication)
    if type_name not in WIRE_TYPES and not package.startswith("work."):
        raise refuse(node, f"port {name} of type {type_name}")
    line = int(node.get("line", "0"))
    return Port(
        name,
        DIRECTIONS[mode],
        type_name,
        vectors,
        _comment_above(lines, line),
        package,
    )


class Read(NamedTuple):
    """As entidades de uma árvore exportada.

    Parameters
    ----------
    entities : list of Entity
        As entidades que foram convertidas.
    failures : dict of str to str
        Para cada entidade que não foi, o motivo.
    """

    entities: list[Entity]
    failures: dict[str, str]


def _entity(
    ctx: Context, unit: Element, path: Path, repository: Path
) -> Entity:
    """Traduz uma declaração de entidade."""
    lines = path.read_text().splitlines()
    return Entity(
        unit.get("identifier", ""),
        path.relative_to(repository).as_posix(),
        tuple(
            _generic(ctx, lines, node)
            for node in unit.findall("generic_chain/el")
        ),
        tuple(
            _port(ctx, lines, node) for node in unit.findall("port_chain/el")
        ),
        _summary(lines),
    )


def entities(
    root: Element, repository: Path, wanted: dict[Path, Path]
) -> Read:
    """Lê as entidades dos arquivos desejados de uma árvore exportada.

    Parameters
    ----------
    root : Element
        A árvore que `dump` devolveu.
    repository : Path
        A raiz do repositório, à qual os nomes dos fontes são relativos.
    wanted : dict of Path to Path
        Os arquivos cujas entidades são lidas, do caminho que o GHDL
        analisou para o arquivo original (o mesmo caminho, a não ser que
        o arquivo tenha sido reduzido).

    Returns
    -------
    Read
        As entidades, na ordem da árvore, e as que usam uma construção
        que a conversão não cobre.
    """
    index = tree_index(root)
    found: list[Entity] = []
    failures: dict[str, str] = {}
    for unit in root.iter("library_unit"):
        analyzed = Path(unit.get("file", ""))
        if unit.get("kind") != "entity_declaration" or analyzed not in wanted:
            continue
        ctx = Context(index, unit.get("id", ""))
        try:
            found.append(_entity(ctx, unit, wanted[analyzed], repository))
        except ExtractError as error:
            failures[unit.get("identifier", "")] = str(error)
    return Read(found, failures)
