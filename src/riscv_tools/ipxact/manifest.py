"""Lê as seções de IP-XACT do `paths.yaml` de um repositório.

Duas seções guardam os dados que uma pessoa escreve. Todo o resto dos
arquivos IP-XACT é gerado a partir do VHDL.

```yaml
ipxact:
  # Entidades (ou componentes de `provides`) sem componente IP-XACT,
  # e o motivo; a lista só muda com justificativa.
  exceptions:
    sdram_ctrl: o limite de uma porta chama dram_a_bits

interfaces:
  generic_register:          # uma entidade
    buses:                   # as interfaces de barramento da entidade
      - name: clock          # único na entidade
        contract: clock      # a definição de barramento seguida
        role: target         # initiator, target, system, ...
        ports: {prefix: i_clk}      # ou {names: [i_clk, i_rst]}
    unbound:                 # portas que não são de nenhuma interface
      i_d: entrada de dados sem contrato de barramento
```

Uma porta pertence a exatamente uma interface ou é listada em `unbound`
com a sua justificativa. A verificação de que toda porta está coberta
roda junto com as definições de barramento.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import yaml

ROLES = frozenset(
    {
        "initiator",
        "target",
        "system",
        "mirroredInitiator",
        "mirroredTarget",
        "mirroredSystem",
        "monitor",
    }
)


@dataclass(frozen=True)
class Bus:
    """Uma interface de barramento de uma entidade.

    Parameters
    ----------
    name : str
        O nome da interface, único na entidade.
    contract : str
        O nome da definição de barramento que ela segue.
    role : str
        O modo da interface (`ROLES`).
    prefix : str
        O prefixo das portas que pertencem a ela, vazio quando `names`
        as lista.
    names : tuple of str
        As portas que pertencem a ela pelo nome.
    """

    name: str
    contract: str
    role: str
    prefix: str
    names: tuple[str, ...]


@dataclass(frozen=True)
class EntityInterfaces:
    """Os dados de interface de uma entidade.

    Parameters
    ----------
    buses : tuple of Bus
        As interfaces de barramento.
    unbound : dict of str to str
        As portas que não são de nenhuma interface, e o motivo.
    """

    buses: tuple[Bus, ...]
    unbound: dict[str, str]


def _section(root: Path) -> dict[str, Any]:
    """Lê o `paths.yaml` como mapeamento, vazio quando não existe."""
    manifest = root / "paths.yaml"
    if not manifest.is_file():
        return {}
    data = yaml.safe_load(manifest.read_text())
    return cast("dict[str, Any]", data) if isinstance(data, dict) else {}


def exceptions(root: Path) -> tuple[dict[str, str], list[str]]:
    """Lê as entidades que não têm componente, com os motivos.

    Parameters
    ----------
    root : Path
        A raiz do repositório.

    Returns
    -------
    tuple of (dict of str to str, list of str)
        As exceções e uma linha para cada erro de formação.
    """
    raw = _section(root).get("ipxact")
    if raw is None:
        return {}, []
    body = cast("dict[str, Any]", raw) if isinstance(raw, dict) else None
    listed = None if body is None else body.get("exceptions", {})
    if not isinstance(listed, dict):
        return {}, ["ipxact.exceptions is a mapping of name to reason"]
    found = cast("dict[Any, Any]", listed)
    problems = [
        f"ipxact.exceptions.{name} is a non-empty reason"
        for name, reason in found.items()
        if not isinstance(reason, str) or not reason.strip()
    ]
    return {str(k): str(v) for k, v in found.items()}, problems


def _ports(
    where: str, raw: Any, problems: list[str]
) -> tuple[str, tuple[str, ...]]:
    """Lê o `prefix` e os `names` de uma interface."""
    if not isinstance(raw, dict):
        return "", ()
    listed = cast("dict[str, Any]", raw)
    prefix = str(listed.get("prefix") or "")
    names = listed.get("names", [])
    if not isinstance(names, list):
        problems.append(f"{where}: `ports.names` is a list")
        return prefix, ()
    return prefix, tuple(str(n) for n in cast("list[Any]", names))


def _bus(entity: str, raw: Any, problems: list[str]) -> Bus | None:
    """Lê uma interface de barramento e relata o que está malformado."""
    where = f"interfaces.{entity}.buses"
    if not isinstance(raw, dict):
        problems.append(f"{where}: an interface is a mapping")
        return None
    body = cast("dict[str, Any]", raw)
    prefix, names = _ports(where, body.get("ports"), problems)
    if not prefix and not names:
        problems.append(f"{where}: `ports` has a `prefix` or `names`")
    problems.extend(
        f"{where}: `{key}` is a non-empty string"
        for key in ("name", "contract")
        if not isinstance(body.get(key), str) or not body.get(key)
    )
    if body.get("role") not in ROLES:
        problems.append(
            f"{where}: `role` is one of {', '.join(sorted(ROLES))}"
        )
    return Bus(
        str(body.get("name", "")),
        str(body.get("contract", "")),
        str(body.get("role", "")),
        prefix,
        names,
    )


def _entity(
    name: str, raw: Any, problems: list[str]
) -> EntityInterfaces | None:
    """Lê os dados de interface de uma entidade."""
    if not isinstance(raw, dict):
        problems.append(f"interfaces.{name}: a mapping with buses and unbound")
        return None
    body = cast("dict[str, Any]", raw)
    listed = body.get("buses", [])
    if not isinstance(listed, list):
        problems.append(f"interfaces.{name}: `buses` is a list")
        listed = cast("list[Any]", [])
    buses = [
        bus
        for item in cast("list[Any]", listed)
        if (bus := _bus(name, item, problems)) is not None
    ]
    names = [bus.name for bus in buses]
    problems.extend(
        f"interfaces.{name}: interface {each} is declared twice"
        for each in sorted({n for n in names if names.count(n) > 1})
    )
    return EntityInterfaces(
        tuple(buses), _unbound(name, body.get("unbound", {}), problems)
    )


def _unbound(name: str, raw: Any, problems: list[str]) -> dict[str, str]:
    """Lê as portas que não são de nenhuma interface e os motivos."""
    listed = cast("dict[Any, Any]", raw) if isinstance(raw, dict) else None
    if listed is None or not all(
        isinstance(v, str) and v.strip() for v in listed.values()
    ):
        problems.append(f"interfaces.{name}.unbound maps a port to a reason")
        return {}
    return {str(k): str(v) for k, v in listed.items()}


def load_interfaces(
    root: Path,
) -> tuple[dict[str, EntityInterfaces], list[str]]:
    """Lê a seção `interfaces` do repositório.

    Parameters
    ----------
    root : Path
        A raiz do repositório.

    Returns
    -------
    tuple of (dict of str to EntityInterfaces, list of str)
        Os dados de cada entidade e uma linha por erro de formação.
    """
    raw = _section(root).get("interfaces")
    if raw is None:
        return {}, []
    if not isinstance(raw, dict):
        return {}, ["interfaces is a mapping of entities"]
    problems: list[str] = []
    found: dict[str, EntityInterfaces] = {}
    for name, body in cast("dict[Any, Any]", raw).items():
        entity = _entity(str(name), body, problems)
        if entity is not None:
            found[str(name)] = entity
    return found, problems


def manifest_problems(root: Path) -> list[str]:
    """Lista o que está malformado nas seções IP-XACT do `paths.yaml`.

    Parameters
    ----------
    root : Path
        A raiz do repositório.

    Returns
    -------
    list of str
        Uma linha por erro de formação, vazia quando as duas seções não
        existem ou estão bem formadas.
    """
    return [*exceptions(root)[1], *load_interfaces(root)[1]]
