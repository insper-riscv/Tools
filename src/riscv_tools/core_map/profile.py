"""O perfil de uma plataforma, com a ISA base e os genéricos ligados.

A plataforma escolhe o perfil em `profile:` (`rv32im`, `rv32em_zicsr`,
...) e diz onde está a especificação dos perfis em `profiles:`, um
caminho relativo ao arquivo da plataforma (o `profiles/matrix.yaml` do
Core). O `--profile NAME` da linha de comando substitui o `profile:` da
plataforma, para que uma matriz de testes rode a mesma plataforma em
muitos perfis sem editá-la.

Zihintntl, Zihintpause, Interrupts (as interrupções de máquina, que o
núcleo habilita com Zicsr), Sscofpmf (a interrupção de estouro de
contador, que precisa de Zihpm e Interrupts) e AccessFaults (as
exceções de falha de acesso do mapa de memória) não estão na
especificação do Core (Zimop e Zicond estão), então a plataforma os liga
com `extras: [Zihintntl, Zihintpause, Interrupts, Sscofpmf]`, que também
sobrevive ao `--profile`. `extras` ainda aceita Zimop e Zicond. Toda
chave que o perfil e os extras não ligam sai falsa.
"""

from pathlib import Path
from typing import Any, cast

from riscv_tools import profiles, run_overrides
from riscv_tools.extensions import TABLE

NUM_REGS = {"i": 32, "e": 16}
# Sem as extensões que ainda não têm hardware, que ninguém pode ligar.
SWITCHES = tuple(
    e.switch
    for e in sorted(TABLE.extensions, key=lambda e: e.map_rank)
    if not e.planned
)

# As extensões que cada uma contém ou exige, como na ISA. O nome do
# perfil não muda: a matriz segue excluindo M com Zmmul e Zicsr com os
# contadores só para dar um nome a cada combinação.
_IMPLIED = tuple(
    (TABLE.get(chosen).switch, TABLE.get(implied).switch)
    for chosen, implied in TABLE.implications()
)

RV32_XLEN = 32
RV64_XLEN = 64
_XLEN_OF_PREFIX = {"rv32": RV32_XLEN, "rv64": RV64_XLEN}


def set_override(name: str | None) -> None:
    """Substitui o perfil de toda plataforma lida a partir de agora.

    Parameters
    ----------
    name : str or None
        O perfil de `--profile`, ou None para seguir cada plataforma.
    """
    run_overrides.update(profile=name)


def _base_of(name: str) -> tuple[str, int]:
    """Lê a letra base e a largura dos registradores de um nome.

    Parameters
    ----------
    name : str
        O nome do perfil.

    Returns
    -------
    tuple of (str, int)
        A letra base, `i` ou `e`, e o `xlen`, 32 para o prefixo `rv32` e
        64 para o prefixo `rv64`.

    Raises
    ------
    ValueError
        Se o nome não começar com `rv32i`, `rv32e`, `rv64i` ou `rv64e`.
    """
    xlen = _XLEN_OF_PREFIX.get(name[:4])
    if xlen is None or name[4:5] not in ("i", "e"):
        raise ValueError(
            f"profile {name!r} must start with rv32i, rv32e, rv64i or rv64e"
        )
    return name[4], xlen


def profile_name(platform: dict[str, Any]) -> str:
    """Nomeia o perfil da plataforma, com a substituição.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    str
        A substituição de `--profile` quando há uma, senão o `profile`
        da plataforma (`rv32i` quando ela não nomeia nenhum), em
        minúsculas.
    """
    return str(
        run_overrides.current().profile or platform.get("profile", "rv32i")
    ).lower()


def xlen_of(platform: dict[str, Any]) -> int:
    """Lê a largura dos registradores do perfil da plataforma.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    int
        32 para um perfil `rv32` e 64 para um `rv64`.

    Raises
    ------
    ValueError
        Se o nome do perfil não tiver um prefixo base válido.
    """
    return _base_of(profile_name(platform))[1]


def _apply_extras(
    generics: dict[str, bool | int], platform: dict[str, Any]
) -> None:
    """Liga os genéricos dos `extras` que a plataforma lista.

    Raises
    ------
    ValueError
        Se um extra não for uma chave, ou o Sscofpmf vier sem Zihpm ou
        sem as interrupções.
    """
    extras = cast("list[Any]", platform.get("extras") or [])
    for extra in extras:
        key = next((e.switch for e in TABLE.extensions if e.name == extra), "")
        if key not in SWITCHES:
            raise ValueError(f"extra {extra!r} is not one of {SWITCHES}")
        generics[key] = True
    _check_extras(generics)


def _check_extras(generics: dict[str, bool | int]) -> None:
    """Confere as regras dos extras ligados."""
    for rule in TABLE.rules:
        # Uma exigência só de extensões da matriz cabe ao perfil, que o
        # `--profile` pode trocar; aqui ficam as que citam outro extra.
        if all(TABLE.get(n).matrix for n in rule.requires):
            continue
        for name in rule.when:
            row = TABLE.get(name)
            # As implicações o Tools liga depois (`with_implied`).
            # Sem hardware a extensão não está em `generics`.
            if row.matrix or not generics.get(row.switch):
                continue
            _require_all(generics, name, rule.requires)


def _require_all(
    generics: dict[str, bool | int], name: str, needs: tuple[str, ...]
) -> None:
    """Recusa o extra ligado sem o que a regra dele exige."""
    rows = [TABLE.get(n) for n in needs]
    if all(generics.get(row.switch) for row in rows):
        return
    what = " and ".join(
        f"{row.name} in the profile"
        if row.matrix
        else f"the {row.name!r} extra"
        for row in rows
    )
    raise ValueError(f"extra {name!r} needs {what}")


def with_implied(
    switches: dict[str, bool | int],
) -> dict[str, bool | int]:
    """Liga as extensões que as escolhidas trazem junto.

    Parameters
    ----------
    switches : dict of {str: bool or int}
        As chaves das extensões (`isa_*` e `priv_*`).

    Returns
    -------
    dict of {str: bool or int}
        Uma cópia com `isa_zmmul` ligado quando `isa_m` está, e
        `isa_zicsr` ligado quando `isa_zicntr` ou `isa_zihpm` está.
    """
    found = dict(switches)
    changed = True
    while changed:
        changed = False
        for chosen, implied in _IMPLIED:
            if found.get(chosen) and not found.get(implied):
                found[implied] = True
                changed = True
    return found


def resolve(
    platform: dict[str, Any], platform_file: Path
) -> tuple[str, dict[str, bool | int], int]:
    """Acha a ISA base, os genéricos e a largura do perfil.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada, com `profile` e, quando os genéricos das
        extensões são pedidos, `profiles`.
    platform_file : Path
        O YAML da plataforma, a que `profiles` é relativo.

    Returns
    -------
    tuple of (str, dict, int)
        A letra base (`i` ou `e`), os genéricos do perfil (`num_regs` e
        as chaves `isa_*` e `priv_*`; sem `profiles` só `num_regs`) e o
        `xlen`, 32
        para um perfil `rv32` e 64 para um `rv64`.

    Raises
    ------
    ValueError
        Se o nome não for um perfil da especificação, não tiver um
        prefixo base válido ou a substituição não tiver especificação
        onde ser procurada.
    """
    name = profile_name(platform)
    spec_ref = platform.get("profiles")
    if spec_ref is None:
        if run_overrides.current().profile:
            raise ValueError("--profile needs `profiles:` in the platform")
        base, xlen = _base_of(name)
        return base, {"num_regs": NUM_REGS[base]}, xlen
    spec = profiles.load_spec(platform_file.parent / str(spec_ref))
    found = profiles.find(spec, name)
    if found is None:
        raise ValueError(f"{name!r} is not a profile of {spec_ref}")
    generics: dict[str, bool | int] = dict.fromkeys(SWITCHES, False)
    generics.update({k.lower(): v for k, v in found.generics.items()})
    _apply_extras(generics, platform)
    base, xlen = _base_of(name)
    return base, generics, xlen


def profile_replaced() -> bool:
    """Diz se `--profile` substitui o perfil das plataformas.

    Returns
    -------
    bool
        True quando há uma substituição definida.
    """
    return bool(run_overrides.current().profile)
