"""Check the semantic consistency rules of IEEE Std 1685-2022.

The schema cannot say that an expression names an existing parameter
or that a value fits its type. This module checks, on one
`ipxact:component` document, the rules of annexes B and C that a single
document can break. Each message begins with the number of the rule.

| Rule | Clause | What is checked |
| :--- | :--- | :--- |
| SCR 1.10 | B.2.1 | the document element is a legal type |
| SCR 5.2 | C.6.2 | `parameterId` on a user or generated parameter |
| SCR 5.13 | C.7 | a value is inside `minimum` and `maximum` |
| SCR 5.14 | 6.15.2.2 | a module parameter stays in its instantiation |
| SCR 5.16 | C.21 | a value resolves to the type of the parameter |
| SCR 5.17 | Annex E | an expression is well formed |
| SCR 5.18 | C.9.2 | an identifier of an expression is a `parameterId` |
| SCR 5.19 | B.2.5 | an expression does not refer to itself |
| SCR 6.26 | 6.15.1.2 | no view means only phantom ports |
| C.29.2 | C.29 | a `viewRef` names a view, once per `wireTypeDefs` |
| C.7.11 | C.7.11 | a vector limit is a non-negative integer |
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
    """Qualify a tag with the IP-XACT namespace."""
    return f"{{{NAMESPACE}}}{name}"


def _text(node: Element | None, tag: str) -> str:
    """Read the text of a child, empty when absent."""
    child = None if node is None else node.find(_tag(tag))
    return "" if child is None else (child.text or "").strip()


class UnresolvedError(ExpressionError):
    """A parameter the user sets, so it has no value to evaluate."""


class _Parameters:
    """The parameters of a component and the value of each one.

    The parameters are indexed by `parameterId`.

    Parameters
    ----------
    root : Element
        The component element.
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
        """Index a parameter and report a missing `parameterId`."""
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
        """List the problems found while the parameters were indexed.

        Returns
        -------
        list of str
            A copy of the problems, in the order they were found.
        """
        return list(self.problems)

    def value_of(self, identifier: str) -> int:
        """Evaluate a parameter, following the ones it names.

        Parameters
        ----------
        identifier : str
            A `parameterId`.

        Returns
        -------
        int
            The value.

        Raises
        ------
        ExpressionError
            If the name does not exist, is circular or has no value.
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
    """Check the syntax, the names and the value of an expression."""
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
    """Check a value against the `minimum` and `maximum` of its node."""
    found: list[str] = []
    low, high = node.get("minimum"), node.get("maximum")
    if low is not None and number < int(low):
        found.append(f"SCR 5.13: parameter {name}: {number} < minimum {low}")
    if high is not None and number > int(high):
        found.append(f"SCR 5.13: parameter {name}: {number} > maximum {high}")
    return found


def _parameter_problems(node: Element, params: _Parameters) -> list[str]:
    """Check that a parameter value fits its type and bounds."""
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
    """Give the smallest and the largest value of a parameter type.

    Parameters
    ----------
    node : Element
        The parameter.
    kind : str
        Its `type`.
    params : _Parameters
        The parameters, for the limits of the vectors.

    Returns
    -------
    tuple of (int or None, int or None)
        The limits, both None when the type has none to check.
    """
    if kind in SIGNED_WIDTHS:
        half = 1 << (SIGNED_WIDTHS[kind] - 1)
        return -half, half - 1
    width = _width(node, params) if kind == "bit" else None
    if width is None:
        return None, None
    return 0, (1 << width) - 1


def _width(node: Element, params: _Parameters) -> int | None:
    """Count the bits of the vectors of a parameter, 1 without them.

    None when a limit has no value here.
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
    """Check the limits of every vector."""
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
    """Tell whether an expression evaluates below zero."""
    try:
        return evaluate(text, params.value_of) < 0
    except ExpressionError:
        return False


def _scopes(root: Element) -> tuple[dict[int, int], dict[str, int]]:
    """Map what is inside each component instantiation.

    Parameters
    ----------
    root : Element
        The component element.

    Returns
    -------
    tuple of (dict of int to int, dict of str to int)
        The instantiation of each element (by `id` of the object) and
        the one that declares each module parameter.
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
    """Check that no expression names a module parameter outside."""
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
    """List the identifiers in the text of an element, if it is one."""
    try:
        return set(identifiers(node.text or ""))
    except ExpressionError:
        return set()


def _view_names(root: Element) -> list[str]:
    """List the names of the views of the component."""
    return [_text(view, "name") for view in root.iter(_tag("view"))]


def _port_problems(root: Element) -> list[str]:
    """Check that a component without views has only phantom ports."""
    if _view_names(root):
        return []
    return [
        f"SCR 6.26: port {_text(port, 'name')} of a component without"
        " views is not phantom"
        for port in root.iter(_tag("port"))
        if _text(port.find(_tag("wire")), "direction") != "phantom"
    ]


def _view_reference_problems(root: Element) -> list[str]:
    """Check that a `viewRef` names a view, once in each list."""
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
    """Check the semantic rules a single component document can break.

    Parameters
    ----------
    path : Path
        The `ipxact:component` file.

    Returns
    -------
    list of str
        One line for each broken rule, naming the rule.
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
