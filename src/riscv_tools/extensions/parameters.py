"""Os parâmetros de circuito da tabela de extensões.

São constantes do `config_pkg` que escolhem como uma extensão é feita
(`MUL_IMPL`, `DIV_RADIX`), e não se ela existe. Deles saem as
declarações, os asserts do `check_config` e a conferência do Tools.
"""

from collections.abc import Mapping
from typing import Any, NamedTuple, cast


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
        O tipo enumerado da constante; vazio para um número.
    planned : bool
        Ainda sem hardware; o `--set` não o aceita.
    """

    name: str
    values: tuple[str, ...]
    default: str
    comment: str
    type: str = ""
    planned: bool = False


class ParameterRule(NamedTuple):
    """Um valor que só vale com certos valores de outro parâmetro.

    Parameters
    ----------
    parameter : str
        O parâmetro preso ao outro quando não está no padrão.
    needs : str
        O outro parâmetro, ou uma constante de extensão.
    any_of : tuple of str
        Os valores do outro que o aceitam; para uma constante, `true`.
    message : str
        A mensagem do assert e do Tools.
    """

    parameter: str
    needs: str
    any_of: tuple[str, ...]
    message: str


def _texts(values: object) -> tuple[str, ...]:
    """Lê uma lista de valores como textos."""
    return tuple(str(v) for v in cast("list[Any]", values))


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
    found: list[Parameter] = []
    for entry in cast("list[dict[str, Any]]", raw.get("parameters") or []):
        row = Parameter(
            name=str(entry["name"]),
            values=_texts(entry["values"]),
            default=str(entry["default"]),
            comment=str(entry["comment"]),
            type=str(entry.get("type") or ""),
            planned=bool(entry.get("planned", False)),
        )
        if row.default not in row.values:
            raise ValueError(f"extension table: bad default of {row.name}")
        found.append(row)
    return tuple(found)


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
        As regras, na ordem do arquivo.

    Raises
    ------
    ValueError
        Quando uma regra cita um parâmetro ou valor desconhecido.
    """
    values = {p.name: p.values for p in parameters}
    found: list[ParameterRule] = []
    entries = cast("list[dict[str, Any]]", raw.get("parameter_rules") or [])
    for entry in entries:
        rule = ParameterRule(
            parameter=str(entry["parameter"]),
            needs=str(entry["needs"]),
            any_of=_texts(entry["any_of"]),
            message=str(entry["message"]),
        )
        # O que não é parâmetro é uma constante booleana de extensão.
        other = values.get(rule.needs, ("true", "false"))
        if rule.parameter not in values or not set(rule.any_of) <= set(other):
            raise ValueError(f"extension table: bad rule {rule.message}")
        found.append(rule)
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
        if row.type:
            lines += [
                f"    -- Valores de {row.name}.",
                f"    type {row.type} is ({', '.join(row.values)});",
            ]
        lines += [
            f"    -- {row.comment}",
            f"    constant {row.name:<10} : {row.type or 'natural'} := "
            f"{values.get(row.name, row.default)};",
        ]
    return "\n".join(lines)


def _any_of(name: str, values: tuple[str, ...]) -> str:
    """Escreve `nome = a or nome = b`; uma booleana vai só pelo nome."""
    if values == ("true",):
        return name
    return " or ".join(f"{name} = {v}" for v in values)


def assert_lines(
    parameters: tuple[Parameter, ...], rules: tuple[ParameterRule, ...]
) -> str:
    """Escreve os asserts dos parâmetros do `check_config`.

    Parameters
    ----------
    parameters : tuple of Parameter
        Os parâmetros; os numéricos ganham o assert de faixa.
    rules : tuple of ParameterRule
        As regras entre eles.

    Returns
    -------
    str
        Um assert por parâmetro numérico e um por regra.
    """
    found = [
        (_any_of(p.name, p.values), f"{p.name} aceita {', '.join(p.values)}")
        for p in parameters
        if not p.type
    ]
    default = {p.name: p.default for p in parameters}
    for rule in rules:
        condition = (
            f"{rule.parameter} = {default[rule.parameter]} or "
            f"{_any_of(rule.needs, rule.any_of)}"
        )
        found.append((condition, rule.message))
    lines: list[str] = []
    for condition, message in found:
        lines += [
            f"        assert {condition}",
            f'            report "{message}"',
            "            severity failure;",
        ]
    return "\n".join(lines)


def check_values(
    parameters: tuple[Parameter, ...],
    rules: tuple[ParameterRule, ...],
    values: Mapping[str, str],
) -> str:
    """Confere os valores escolhidos como o `check_config` faria.

    Parameters
    ----------
    parameters : tuple of Parameter
        Os parâmetros.
    rules : tuple of ParameterRule
        As regras entre eles.
    values : mapping of {str: str}
        Os valores escolhidos e as constantes de extensão que uma regra
        cita; um parâmetro que faltar fica no padrão.

    Returns
    -------
    str
        A mensagem do primeiro valor ou regra recusado; vazia se nenhum.
    """
    chosen = dict(values)
    chosen.update({p.name: values.get(p.name, p.default) for p in parameters})
    for row in parameters:
        if chosen[row.name] not in row.values:
            return f"{row.name} accepts {', '.join(row.values)}"
    default = {p.name: p.default for p in parameters}
    for rule in rules:
        moved = chosen[rule.parameter] != default[rule.parameter]
        if moved and chosen.get(rule.needs) not in rule.any_of:
            return rule.message
    return ""
