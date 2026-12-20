"""Convenções de cabeçalho por teste, lidas de comentários no .c/.S.

    // RV32_EXT: M,A           extensões somadas à base rv32i
    // RV32_TEST_KIND: unit    (padrão) PASS/FAIL só pelo tohost
    // RV32_TEST_KIND: memory  também compara a memória de dados com um
                               golden JSON
    // RV32_TIMEOUT_S: 5       segundos de espera pelo tohost

As extensões podem vir em qualquer ordem; elas são normalizadas com
isa.canonical_order. Sem um cabeçalho de timeout vale o timeout padrão
do projeto.
"""

import re
from typing import Any

from riscv_tools.extensions import TABLE

# As extensões `S*` com hardware, que um cabeçalho de teste pode citar.
_SUPERVISOR = frozenset(
    e.name.upper()
    for e in TABLE.extensions
    if e.name.startswith("S") and not e.planned
)
EXT_RE = re.compile(r"^\s*//\s*RV32_EXT:\s*(.+?)\s*$", re.MULTILINE)
KIND_RE = re.compile(
    r"^\s*//\s*RV32_TEST_KIND:\s*(unit|memory)\s*$", re.MULTILINE
)
TIMEOUT_RE = re.compile(
    r"^\s*//\s*RV32_TIMEOUT_S:\s*([0-9.]+)\s*$", re.MULTILINE
)


def canonical_march(isa_cfg: dict[str, Any], ext_csv: str) -> str:
    """Monta o `-march=` normalizado de um cabeçalho `RV32_EXT`.

    Parameters
    ----------
    isa_cfg : dict of {str: Any}
        A seção `isa:` da configuração do projeto: precisa de `base` (a
        letra da ISA base, sempre implícita, por exemplo "i") e
        `canonical_order` (a ordem das letras de extensão pela qual
        ordenar).
    ext_csv : str
        A lista de extensões crua, separada por vírgulas, do cabeçalho
        `// RV32_EXT:` de um teste (por exemplo "M,A"), ou "" se o teste
        não tem esse cabeçalho.

    Returns
    -------
    str
        A string march completa, por exemplo "rv32ima" ou
        "rv32im_zicsr". A ordem das extensões em ext_csv não afeta o
        resultado; "M,A" e "A,M" produzem a mesma string, conforme
        canonical_order.

    Raises
    ------
    ValueError
        ext_csv cita uma letra que não está em
        isa_cfg["canonical_order"] ou uma extensão `S*` que o core não
        tem.
    """
    base = "rv32" + isa_cfg["base"]
    if not ext_csv:
        return base
    order = isa_cfg["canonical_order"]
    names = {e.strip().upper() for e in ext_csv.split(",") if e.strip()}
    # As extensões de várias letras começam com Z ou S e vêm depois das
    # de uma letra, cada uma precedida de "_", as Z primeiro e cada
    # grupo em ordem alfabética.
    multi = {n for n in names if len(n) > 1 and n[0] == "Z"}
    multi |= names & _SUPERVISOR
    letters = names - multi
    unknown = letters - set(order)
    if unknown:
        raise ValueError(
            f"Unknown extension(s) {sorted(unknown)}; add them to "
            f"isa.canonical_order in config.yaml"
        )
    sorted_ext = "".join(
        letter for letter in order if letter in letters
    ).lower()
    ordered = sorted(multi, key=lambda name: (name[0] != "Z", name))
    sorted_multi = "".join(f"_{name.lower()}" for name in ordered)
    return base + sorted_ext + sorted_multi


def header_timeout_s(text: str) -> float | None:
    """Lê o cabeçalho `RV32_TIMEOUT_S` de uma fonte de teste.

    Parameters
    ----------
    text : str
        O conteúdo completo do arquivo fonte.

    Returns
    -------
    float or None
        Os segundos do cabeçalho, ou None quando não há um.
    """
    match = TIMEOUT_RE.search(text)
    return float(match.group(1)) if match else None


def parse_header(
    isa_cfg: dict[str, Any], default_timeout_seconds: float, text: str
) -> tuple[str, str, float]:
    """Resolve os cabeçalhos de um teste em valores de build e run.

    Lê os comentários de cabeçalho
    `RV32_EXT`/`RV32_TEST_KIND`/`RV32_TIMEOUT_S`.

    Parameters
    ----------
    isa_cfg : dict of {str: Any}
        A seção `isa:` da configuração do projeto: repassada direto a
        canonical_march.
    default_timeout_seconds : float
        Timeout usado quando a fonte não tem o cabeçalho
        `// RV32_TIMEOUT_S:` (normalmente
        cfg["quartus"]["default_timeout_seconds"]).
    text : str
        O conteúdo completo do arquivo fonte onde procurar os
        comentários de cabeçalho.

    Returns
    -------
    tuple of (str, str, float)
        Uma tupla (march, kind, timeout_s): a string `-march=`
        normalizada (ver canonical_march), o tipo do teste ("unit" ou
        "memory", "unit" se o cabeçalho estiver ausente) e o timeout em
        segundos (default_timeout_seconds se o cabeçalho estiver
        ausente).
    """
    ext_match = EXT_RE.search(text)
    ext_csv = ext_match.group(1) if ext_match else ""
    kind_match = KIND_RE.search(text)
    kind = kind_match.group(1) if kind_match else "unit"
    own_timeout = header_timeout_s(text)
    timeout_s = (
        float(default_timeout_seconds) if own_timeout is None else own_timeout
    )
    march = canonical_march(isa_cfg, ext_csv)
    return march, kind, timeout_s
