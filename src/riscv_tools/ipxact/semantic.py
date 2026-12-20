"""Verifica as regras de consistência semântica da IEEE Std 1685-2022.

O esquema não consegue dizer que uma expressão cita um parâmetro
existente nem que um valor cabe no seu tipo. Este módulo verifica, em um
documento `ipxact:component`, as regras dos anexos B e C que um único
documento pode violar. Cada mensagem começa com o número da regra.

| Regra | Cláusula | O que é verificado |
| :--- | :--- | :--- |
| SCR 1.10 | B.2.1 | o elemento do documento é um tipo permitido |
| SCR 5.2 | C.6.2 | `parameterId` em parâmetro de usuário ou gerado |
| SCR 5.13 | C.7 | um valor está entre `minimum` e `maximum` |
| SCR 5.14 | 6.15.2.2 | um module parameter fica na sua instanciação |
| SCR 5.16 | C.21 | um valor resolve para o tipo do parâmetro |
| SCR 5.17 | Anexo E | uma expressão é bem formada |
| SCR 5.18 | C.9.2 | um identificador de expressão é um `parameterId` |
| SCR 5.19 | B.2.5 | uma expressão não se refere a si mesma |
| SCR 6.26 | 6.15.1.2 | sem view, só há portas phantom |
| C.29.2 | C.29 | `viewRef` cita uma view, uma vez por `wireTypeDefs` |
| C.7.11 | C.7.11 | o limite de um vetor é um inteiro não negativo |
"""

from collections import Counter
from pathlib import Path
from xml.etree.ElementTree import Element

from defusedxml import ElementTree

from riscv_tools.ipxact.component import NAMESPACE
from riscv_tools.ipxact.sv_expr import (
    ExpressionError,
    evaluate,
    identifiers,
)

LEGAL_ROOTS = frozenset(
    {
        "abstractor",
        "abstractionDefinition",
        "busDefinition",
        "component",
        "design",
        "designConfiguration",
        "generatorChain",
        "typeDefinitions",
        "catalog",
    }
)
LIMITS = ("left", "right")
# Elementos cujo texto é uma expressão; nome, descrição e caminho de
# arquivo são texto livre.
EXPRESSIONS = (
    "value",
    "left",
    "right",
    "baseAddress",
    "addressOffset",
    "bitOffset",
    "range",
    "width",
    "dim",
    "stride",
    "size",
)
# Largura em bits dos tipos inteiros com sinal do SystemVerilog.
SIGNED_WIDTHS = {"byte": 8, "shortint": 16, "int": 32, "longint": 64}


def _tag(name: str) -> str:
    """Qualifica uma tag com o namespace do IP-XACT."""
    return f"{{{NAMESPACE}}}{name}"


def _text(node: Element | None, tag: str) -> str:
    """Lê o texto de um filho, vazio quando não existe."""
    child = None if node is None else node.find(_tag(tag))
    return "" if child is None else (child.text or "").strip()


class UnresolvedError(ExpressionError):
    """Parâmetro definido pelo usuário, sem valor para avaliar."""


class _Parameters:
    """Os parâmetros de um componente e o valor de cada um.

    Os parâmetros são indexados por `parameterId`.

    Parameters
    ----------
    root : Element
        O elemento do componente.
    """

    def __init__(self, root: Element) -> None:
        self.nodes: dict[str, Element] = {}
        self.module_ids: set[str] = set()
        self.problems: list[str] = []
        self.cache: dict[str, int] = {}
        self.stack: list[str] = []
        for tag in ("parameter", "moduleParameter"):
            for node in root.iter(_tag(tag)):
                self._add(node, tag == "moduleParameter")

    def _add(self, node: Element, module: bool) -> None:
        """Indexa um parâmetro e relata a falta de `parameterId`."""
        identifier = node.get("parameterId", "")
        if node.get("resolve", "immediate") in ("user", "generated") and (
            not identifier
        ):
            self.problems.append(
                f"SCR 5.2: parameter {_text(node, 'name')} resolves to"
                " user or generated and has no parameterId"
            )
        if identifier:
            self.nodes[identifier] = node
            if module:
                self.module_ids.add(identifier)

    def report(self) -> list[str]:
        """Lista os problemas achados na indexação dos parâmetros.

        Returns
        -------
        list of str
            Uma cópia dos problemas, na ordem em que foram achados.
        """
        return list(self.problems)

    def value_of(self, identifier: str) -> int:
        """Avalia um parâmetro, seguindo os que ele cita.

        Parameters
        ----------
        identifier : str
            Um `parameterId`.

        Returns
        -------
        int
            O valor.

        Raises
        ------
        ExpressionError
            Se o nome não existe, é circular ou não tem valor.
        """
        if identifier in self.cache:
            return self.cache[identifier]
        if identifier not in self.nodes:
            raise ExpressionError(
                f"SCR 5.18: {identifier!r} is not a parameterId"
            )
        if identifier in self.stack:
            chain = " -> ".join([*self.stack, identifier])
            raise ExpressionError(f"SCR 5.19: {chain}")
        text = _text(self.nodes[identifier], "value")
        if not text:
            raise UnresolvedError(identifier)
        self.stack.append(identifier)
        try:
            value = evaluate(text, self.value_of)
        finally:
            self.stack.pop()
        self.cache[identifier] = value
        return value


def _expression_problems(
    where: str, text: str, params: _Parameters
) -> list[str]:
    """Verifica a sintaxe, os nomes e o valor de uma expressão."""
    try:
        evaluate(text, params.value_of)
    except UnresolvedError:
        return []
    except ExpressionError as error:
        message = str(error)
        rule = "" if message.startswith("SCR") else "SCR 5.17: "
        return [f"{rule}{where}: {message}"]
    return []


def _bound_problems(node: Element, name: str, number: int) -> list[str]:
    """Verifica um valor contra o `minimum` e o `maximum` do seu nó."""
    found: list[str] = []
    low, high = node.get("minimum"), node.get("maximum")
    if low is not None and number < int(low):
        found.append(f"SCR 5.13: parameter {name}: {number} < minimum {low}")
    if high is not None and number > int(high):
        found.append(f"SCR 5.13: parameter {name}: {number} > maximum {high}")
    return found


def _parameter_problems(node: Element, params: _Parameters) -> list[str]:
    """Verifica se o valor do parâmetro cabe no tipo e nos limites."""
    name, text = _text(node, "name"), _text(node, "value")
    kind = node.get("type", "string")
    if not text or kind == "string":
        return []
    found = _expression_problems(f"parameter {name}", text, params)
    if found:
        return found
    try:
        number = evaluate(text, params.value_of)
    except UnresolvedError:
        return []
    low, high = _type_range(node, kind, params)
    if (low is not None and number < low) or (
        high is not None and number > high
    ):
        return [f"SCR 5.16: parameter {name}: {text!r} is not of type {kind}"]
    return _bound_problems(node, name, number)


def _type_range(
    node: Element, kind: str, params: _Parameters
) -> tuple[int | None, int | None]:
    """Dá o menor e o maior valor de um tipo de parâmetro.

    Parameters
    ----------
    node : Element
        O parâmetro.
    kind : str
        O seu `type`.
    params : _Parameters
        Os parâmetros, para os limites dos vetores.

    Returns
    -------
    tuple of (int or None, int or None)
        Os limites, ambos None quando o tipo não tem o que verificar.
    """
    if kind in SIGNED_WIDTHS:
        half = 1 << (SIGNED_WIDTHS[kind] - 1)
        return -half, half - 1
    width = _width(node, params) if kind == "bit" else None
    if width is None:
        return None, None
    return 0, (1 << width) - 1


def _width(node: Element, params: _Parameters) -> int | None:
    """Conta os bits dos vetores de um parâmetro, 1 quando não há vetor.

    Devolve None quando um limite não tem valor aqui.
    """
    width = 1
    for vector in node.findall(f"{_tag('vectors')}/{_tag('vector')}"):
        try:
            left, right = (
                evaluate(_text(vector, limit), params.value_of)
                for limit in LIMITS
            )
        except ExpressionError:
            return None
        width *= abs(left - right) + 1
    return width


def _vector_problems(root: Element, params: _Parameters) -> list[str]:
    """Verifica os limites de todos os vetores."""
    found: list[str] = []
    for node in root.iter():
        short = node.tag.split("}")[-1]
        if short not in LIMITS or node.tag != _tag(short):
            continue
        text = (node.text or "").strip()
        where = f"{short} limit of a vector"
        problems = _expression_problems(where, text, params)
        found.extend(problems)
        if not problems and _negative(text, params):
            found.append(f"C.7.11: {where}: {text!r} is negative")
    return found


def _negative(text: str, params: _Parameters) -> bool:
    """Diz se uma expressão resulta em valor menor que zero."""
    try:
        return evaluate(text, params.value_of) < 0
    except ExpressionError:
        return False


def _scopes(root: Element) -> tuple[dict[int, int], dict[str, int]]:
    """Mapeia o que está dentro de cada instanciação de componente.

    Parameters
    ----------
    root : Element
        O elemento do componente.

    Returns
    -------
    tuple of (dict of int to int, dict of str to int)
        A instanciação de cada elemento (pelo `id` do objeto) e a que
        declara cada module parameter.
    """
    inside: dict[int, int] = {}
    owner: dict[str, int] = {}
    for scope in root.iter(_tag("componentInstantiation")):
        inside.update({id(node): id(scope) for node in scope.iter()})
        owner.update(
            {
                node.get("parameterId", ""): id(scope)
                for node in scope.iter(_tag("moduleParameter"))
            }
        )
    return inside, owner


def _outside_use(root: Element, params: _Parameters) -> list[str]:
    """Verifica se nenhuma expressão cita module parameter de fora."""
    inside, owner = _scopes(root)
    tags = {_tag(name) for name in EXPRESSIONS}
    return [
        f"SCR 5.14: {name!r} is a module parameter used outside"
        " its instantiation"
        for node in root.iter()
        if node.tag in tags
        for name in sorted(_names(node) & params.module_ids)
        if owner.get(name) != inside.get(id(node))
    ]


def _names(node: Element) -> set[str]:
    """Lista os identificadores no texto de um elemento, se houver."""
    try:
        return set(identifiers(node.text or ""))
    except ExpressionError:
        return set()


def _view_names(root: Element) -> list[str]:
    """Lista os nomes das views do componente."""
    return [_text(view, "name") for view in root.iter(_tag("view"))]


def _port_problems(root: Element) -> list[str]:
    """Verifica se um componente sem views só tem portas phantom."""
    if _view_names(root):
        return []
    return [
        f"SCR 6.26: port {_text(port, 'name')} of a component without"
        " views is not phantom"
        for port in root.iter(_tag("port"))
        if _text(port.find(_tag("wire")), "direction") != "phantom"
    ]


def _view_reference_problems(root: Element) -> list[str]:
    """Verifica se um `viewRef` cita uma view, uma vez em cada lista."""
    views = _view_names(root)
    found: list[str] = []
    for defs in root.iter(_tag("wireTypeDefs")):
        refs = [(ref.text or "").strip() for ref in defs.iter(_tag("viewRef"))]
        found.extend(
            f"C.29.2: viewRef {ref!r} names no view"
            for ref in refs
            if ref not in views
        )
        found.extend(
            f"C.29.2: view {ref!r} is referenced more than once"
            for ref, count in Counter(refs).items()
            if count > 1
        )
    return found


def check_component(path: Path) -> list[str]:
    """Verifica as regras semânticas que um só componente pode violar.

    Parameters
    ----------
    path : Path
        O arquivo `ipxact:component`.

    Returns
    -------
    list of str
        Uma linha por regra violada, com o nome da regra.
    """
    root = ElementTree.parse(path).getroot()
    if root is None:
        return [f"SCR 1.10: {path.name}: no document element"]
    name = root.tag.split("}")[-1]
    if name not in LEGAL_ROOTS:
        return [f"SCR 1.10: {path.name}: {name} is not a document type"]
    params = _Parameters(root)
    found = params.report()
    for node in root.iter(_tag("parameter")):
        found.extend(_parameter_problems(node, params))
    found.extend(_vector_problems(root, params))
    found.extend(_outside_use(root, params))
    found.extend(_port_problems(root))
    found.extend(_view_reference_problems(root))
    return [f"{path.name}: {line}" for line in dict.fromkeys(found)]
