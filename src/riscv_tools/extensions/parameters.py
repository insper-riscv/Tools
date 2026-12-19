"""Os parâmetros de circuito da tabela de extensões.

São constantes do `config_pkg` que escolhem como uma extensão é feita
(`MUL_IMPL`, `DIV_RADIX`), e não se ela existe. Deles saem as
declarações, os asserts do `check_config` e a conferência do Tools.
"""

import re
from collections.abc import Mapping
from typing import Any, NamedTuple, cast

# O tipo de um parâmetro que só liga ou desliga.
BOOLEAN = "boolean"
_SWITCH = ("false", "true")


class Parameter(NamedTuple):
    """Um parâmetro da tabela.

    Parameters
    ----------
    name : str
        A constante do `config_pkg`, como `MUL_IMPL`.
    values : tuple of str
        Os valores aceitos.
    default : str
        O valor no pacote padrão.
    comment : str
        Comentário da declaração.
    type : str
        O tipo enumerado da constante, `boolean` para um que liga ou
        desliga (valores `false` e `true`) e vazio para um número.
    planned : bool
        Ainda sem hardware; o `--set` não o aceita.
    planned_values : tuple of str
        Valores já declarados no tipo mas ainda recusados.
    """

    name: str
    values: tuple[str, ...]
    default: str
    comment: str
    type: str = ""
    planned: bool = False
    planned_values: tuple[str, ...] = ()


class Condition(NamedTuple):
    """Um nome que vale (ou não vale) um de alguns valores.

    Parameters
    ----------
    name : str
        Um parâmetro, uma constante de extensão, `RV64` ou `RVE`.
    values : tuple of str
        Os valores da lista.
    negated : bool
        A condição vale quando o nome está fora da lista.
    """

    name: str
    values: tuple[str, ...]
    negated: bool = False

    def holds(self, chosen: Mapping[str, str]) -> bool:
        """Diz se a condição vale para os valores escolhidos."""
        # Uma constante que ninguém escreveu está desligada.
        value = chosen.get(self.name, "false")
        return (value in self.values) != self.negated


class ParameterRule(NamedTuple):
    """Uma combinação que o `check_config` e o Tools recusam.

    Parameters
    ----------
    when : tuple of Condition
        A regra se aplica quando todas valem.
    needs : tuple of Condition
        Com a regra aplicada, todas têm de valer.
    message : str
        A mensagem do assert e do Tools.
    not_on : tuple of str
        Alvos (`target` da plataforma) que recusam a combinação. Uma
        regra com alvo não vira assert, porque o pacote não o conhece.
    """

    when: tuple[Condition, ...]
    needs: tuple[Condition, ...]
    message: str
    not_on: tuple[str, ...] = ()


def _texts(values: object) -> tuple[str, ...]:
    """Lê uma lista de valores como textos; booleanos em minúsculas."""
    return tuple(
        str(v).lower() if isinstance(v, bool) else str(v)
        for v in cast("list[Any]", values)
    )


def _parameter(entry: Mapping[str, Any]) -> Parameter:
    """Monta um parâmetro e confere o padrão."""
    kind = str(entry.get("type") or "")
    values = _SWITCH if kind == BOOLEAN else _texts(entry["values"])
    row = Parameter(
        name=str(entry["name"]),
        values=values,
        default=_texts([entry["default"]])[0],
        comment=str(entry["comment"]),
        type=kind,
        planned=bool(entry.get("planned", False)),
        planned_values=_texts(entry.get("planned_values") or []),
    )
    if row.default not in row.values:
        raise ValueError(f"extension table: bad default of {row.name}")
    if not set(row.planned_values) <= set(row.values) - {row.default}:
        raise ValueError(f"extension table: bad planned value of {row.name}")
    return row


def load_parameters(raw: Mapping[str, Any]) -> tuple[Parameter, ...]:
    """Monta os parâmetros da tabela lida do YAML.

    Parameters
    ----------
    raw : mapping
        O YAML da tabela.

    Returns
    -------
    tuple of Parameter
        Os parâmetros, na ordem do arquivo.

    Raises
    ------
    ValueError
        Quando o padrão não está entre os valores.
    """
    entries = cast("list[dict[str, Any]]", raw.get("parameters") or [])
    return tuple(_parameter(entry) for entry in entries)


def _condition(name: str, written: object) -> Condition:
    """Lê `[valores]` ou `{not: [valores]}`."""
    if isinstance(written, dict):
        listed = cast("dict[str, object]", written)["not"]
        return Condition(name, _texts(listed), negated=True)
    return Condition(name, _texts(cast("list[object]", written)))


def _conditions(written: object) -> tuple[Condition, ...]:
    """Lê um mapa de nome para condição, na ordem do arquivo."""
    items = cast("dict[str, Any]", written or {}).items()
    return tuple(_condition(str(name), value) for name, value in items)


def _trigger(
    name: str, entry: Mapping[str, Any], values: Mapping[str, Parameter]
) -> Condition:
    """Dá quando uma regra se aplica a `name`.

    Sem `is`, um parâmetro aplica a regra fora do padrão e uma constante
    de extensão quando ligada.
    """
    if "is" in entry:
        return _condition(name, entry["is"])
    if name in values:
        return Condition(name, (values[name].default,), negated=True)
    return Condition(name, ("true",))


def _check_condition(
    condition: Condition, values: Mapping[str, Parameter], message: str
) -> None:
    """Recusa um valor que o nome citado não pode ter."""
    row = values.get(condition.name)
    # O que não é parâmetro é uma constante booleana.
    known = row.values if row else _SWITCH
    if not set(condition.values) <= set(known):
        raise ValueError(f"extension table: bad rule {message}")


def _rule(
    name: str, entry: Mapping[str, Any], values: Mapping[str, Parameter]
) -> ParameterRule:
    """Monta a regra de um dos nomes de uma entrada."""
    also = _conditions(entry.get("also"))
    rule = ParameterRule(
        when=(_trigger(name, entry, values), *also),
        needs=_conditions(entry.get("needs")),
        message=str(entry["message"]).replace("{parameter}", name),
        not_on=_texts(entry.get("not_on") or []),
    )
    if not rule.needs and not rule.not_on:
        raise ValueError(f"extension table: empty rule {rule.message}")
    for condition in (*rule.when, *rule.needs):
        _check_condition(condition, values, rule.message)
    return rule


def load_parameter_rules(
    raw: Mapping[str, Any], parameters: tuple[Parameter, ...]
) -> tuple[ParameterRule, ...]:
    """Monta as regras entre parâmetros da tabela lida do YAML.

    Parameters
    ----------
    raw : mapping
        O YAML da tabela.
    parameters : tuple of Parameter
        Os parâmetros que as regras podem citar.

    Returns
    -------
    tuple of ParameterRule
        As regras, na ordem do arquivo; uma entrada com uma lista em
        `parameter` vira uma regra por nome.

    Raises
    ------
    ValueError
        Quando uma regra cita um valor desconhecido ou não exige nada.
    """
    values = {p.name: p for p in parameters}
    found: list[ParameterRule] = []
    entries = cast("list[dict[str, Any]]", raw.get("parameter_rules") or [])
    for entry in entries:
        named = entry["parameter"]
        listed = isinstance(named, list)
        names = _texts(cast("list[object]", named if listed else [named]))
        found += [_rule(name, entry, values) for name in names]
    return tuple(found)


def declaration_lines(
    parameters: tuple[Parameter, ...], values: Mapping[str, str]
) -> str:
    """Declara os tipos e as constantes dos parâmetros.

    Parameters
    ----------
    parameters : tuple of Parameter
        Os parâmetros.
    values : mapping of {str: str}
        O valor de cada um; o que faltar fica no padrão.

    Returns
    -------
    str
        Um comentário e uma constante por parâmetro, depois do tipo
        enumerado quando há um.
    """
    lines: list[str] = []
    for row in parameters:
        if row.type and row.type != BOOLEAN:
            lines += [
                f"    -- Valores de {row.name}.",
                f"    type {row.type} is ({', '.join(row.values)});",
            ]
        value = values.get(row.name, row.default)
        if row.type == BOOLEAN:
            value = str(value).lower()
        lines += [
            f"    -- {row.comment}",
            f"    constant {row.name:<10} : {row.type or 'natural'} := "
            f"{value};",
        ]
    return "\n".join(lines)


_LINE = 120
# Acima disto, uma faixa que começa em 0 vira um só `<=`.
_LONG_RANGE = 4


def _wrapped(text: str) -> list[str]:
    """Quebra um assert longo antes de um `or` ou `and`."""
    first, *pieces = re.split(r" (?=(?:or|and) )", text)
    lines = [first]
    for piece in pieces:
        if len(lines[-1]) + len(piece) + 1 > _LINE:
            lines.append(f"            {piece}")
        else:
            lines[-1] += f" {piece}"
    return lines


def _accepted(row: Parameter) -> str:
    """Escreve o assert de faixa de um parâmetro numérico."""
    contiguous = tuple(str(n) for n in range(len(row.values)))
    if len(row.values) > _LONG_RANGE and row.values == contiguous:
        return f"{row.name} <= {row.values[-1]}"
    return _expression(Condition(row.name, row.values), joined=False)


def assert_block(condition: str, message: str) -> list[str]:
    """Escreve um assert do `check_config`.

    Parameters
    ----------
    condition : str
        A expressão VHDL.
    message : str
        A mensagem.

    Returns
    -------
    list of str
        As linhas do assert.
    """
    return [
        *_wrapped(f"        assert {condition}"),
        f'            report "{message}"',
        "            severity failure;",
    ]


def _term(name: str, value: str, negated: bool) -> str:
    """Compara um nome com um valor; uma booleana vai só pelo nome."""
    if value in _SWITCH:
        return name if (value == "true") != negated else f"not {name}"
    return f"{name} {'/=' if negated else '='} {value}"


def _expression(condition: Condition, joined: bool) -> str:
    """Escreve uma condição; entre parênteses se vai num `and`."""
    operator = " and " if condition.negated else " or "
    terms = [
        _term(condition.name, v, condition.negated) for v in condition.values
    ]
    text = operator.join(terms)
    return f"({text})" if joined and len(terms) > 1 else text


def _opposite(condition: Condition, default: Mapping[str, str]) -> str:
    """Escreve a negação de uma condição do `when`."""
    name, values = condition.name, condition.values
    # O caso comum, `parâmetro = padrão`, sai direto.
    if condition.negated and values == (default.get(name),):
        return _term(name, values[0], negated=False)
    other = Condition(name, values, not condition.negated)
    return _expression(other, joined=True)


def _rule_condition(rule: ParameterRule, default: Mapping[str, str]) -> str:
    """Escreve `not quando or exigências`."""
    either = [_opposite(c, default) for c in rule.when]
    if len(rule.needs) == 1:
        # A negação junta com `and`, que não se mistura ao `or`.
        need = rule.needs[0]
        either.append(_expression(need, joined=need.negated))
    else:
        both = " and ".join(_expression(c, joined=True) for c in rule.needs)
        either.append(f"({both})")
    return " or ".join(either)


def assert_lines(
    parameters: tuple[Parameter, ...], rules: tuple[ParameterRule, ...]
) -> str:
    """Escreve os asserts dos parâmetros do `check_config`.

    Parameters
    ----------
    parameters : tuple of Parameter
        Os parâmetros; os numéricos ganham o assert de faixa e os
        valores ainda recusados um assert cada.
    rules : tuple of ParameterRule
        As regras entre eles; as que dependem do alvo ficam de fora.

    Returns
    -------
    str
        Os asserts.
    """
    found = [
        (_accepted(p), f"{p.name} aceita {', '.join(p.values)}")
        for p in parameters
        if not p.type
    ]
    found += [
        (f"{p.name} /= {value}", f"{p.name} ainda nao aceita {value}")
        for p in parameters
        for value in p.planned_values
    ]
    default = {p.name: p.default for p in parameters}
    found += [
        (_rule_condition(rule, default), rule.message)
        for rule in rules
        if rule.needs
    ]
    lines: list[str] = []
    for condition, message in found:
        lines += assert_block(condition, message)
    return "\n".join(lines)


def _chosen(
    parameters: tuple[Parameter, ...], values: Mapping[str, str]
) -> dict[str, str]:
    """Completa os valores com os padrões; booleanos em minúsculas."""
    chosen = dict(values)
    for row in parameters:
        value = values.get(row.name, row.default)
        chosen[row.name] = value.lower() if row.type == BOOLEAN else value
    return chosen


def _value_problem(row: Parameter, value: str) -> str:
    """Recusa um valor fora da lista ou ainda sem hardware."""
    if value not in row.values:
        return f"{row.name} accepts {', '.join(row.values)}"
    if value in row.planned_values:
        return f"{row.name} {value} has no hardware yet"
    return ""


def _rule_problem(
    rule: ParameterRule, chosen: Mapping[str, str], target: str
) -> str:
    """Dá a mensagem de uma regra quebrada, vazia se não está."""
    if not all(c.holds(chosen) for c in rule.when):
        return ""
    met = all(c.holds(chosen) for c in rule.needs)
    return rule.message if target in rule.not_on or not met else ""


def check_values(
    parameters: tuple[Parameter, ...],
    rules: tuple[ParameterRule, ...],
    values: Mapping[str, str],
    target: str = "",
) -> str:
    """Confere os valores escolhidos como o `check_config` faria.

    Parameters
    ----------
    parameters : tuple of Parameter
        Os parâmetros.
    rules : tuple of ParameterRule
        As regras entre eles.
    values : mapping of {str: str}
        Os valores escolhidos e as constantes que uma regra cita; um
        parâmetro que faltar fica no padrão.
    target : str, optional
        O `target` da plataforma, para as regras que dependem dele.

    Returns
    -------
    str
        A mensagem do primeiro valor ou regra recusado; vazia se nenhum.
    """
    chosen = _chosen(parameters, values)
    found = [_value_problem(row, chosen[row.name]) for row in parameters]
    found += [_rule_problem(rule, chosen, target) for rule in rules]
    return next((message for message in found if message), "")
