"""O `-march`, o `-mabi` e o multilib de um core.

O bloco `core` de uma plataforma (`xlen`, `base` e `extensions`, os
extras incluídos) decide como um programa é compilado para ele. Este
módulo transforma o bloco no `-march` e no `-mabi` do GCC e diz que
multilib da picolibc os dois escolhem.

O `-march` é montado nesta ordem:

1. `rv32i` ou `rv32e` (`rv64i` e `rv64e` para 64 bits), com um `m`
   quando o core tem `M` e um `b` quando tem `B` (`Zba`, `Zbb` e
   `Zbs`).
2. `Zicclsm`, `Zicsr`, `Zicntr`, `Zihpm`, `Zifencei`, `Zimop`, `Zicond`,
   `Zmmul` e as demais extensões de manipulação de bits e comprimidas,
   cada uma como `_<name>`, na ordem da matriz de perfis do Core. Uma
   extensão que outra liga fica de fora, exceto a `Zicsr`, que o GCC
   quer explícita ao lado de `Zicntr`, `Zihpm` e `Zcmt`; `Zce`
   representa `Zca`, `Zcb`, `Zcmp` e `Zcmt`.
3. `Ztso`, `Zihintntl` e `Zihintpause`, que o GCC aceita.

`C` é outro nome de `Zca`, com o seu `-march` e o seu multilib. `Zilsd`
e `Zclsd` são linhas do grupo comprimido da matriz.

`Interrupts`, `Sscofpmf` e `AccessFaults` não são ISA, por isso ficam de
fora. O `-mabi` é `ilp32` para a base I e `ilp32e` para a base E (`lp64`
e `lp64e` para 64 bits).

Só a base, a multiplicação, as instruções comprimidas e a letra `B`
escolhem o multilib, então vinte e quatro bibliotecas cobrem todos os
perfis de uma largura. São `rv32i`, `rv32i_zmmul` e `rv32im_zmmul` para
a base I, e `rv32ic_zca`, `rv32ic_zmmul_zca` e `rv32imc_zmmul_zca` com
qualquer de `Zca`, `Zcb`, `Zcmp`, `Zcmt`, `Zcmop` ou `Zce`; as mesmas
seis com `rv32e` para a base E, as mesmas doze com `_zba_zbb_zbs` no fim
para um core que tem `B`, e as mesmas vinte e quatro com `rv64` no nome
e as ABIs `lp64` e `lp64e` para 64 bits. Um core que tem só algumas de
`Zba`, `Zbb` e `Zbs` usa a biblioteca sem elas, como o compilador a
escolhe. A imagem tem as duas larguras.
"""

from typing import Any, cast

from riscv_tools.extensions import TABLE
from riscv_tools.extensions.combine import aliased, canonical
from riscv_tools.memory_map.core_profile import (
    IMPLYING_ZICSR,
    LETTERS,
    NAME_ORDER,
    legacy_to_core,
)
from riscv_tools.memory_map.profile import profile_name

# Extensões que o GCC aceita e que não mudam a biblioteca.
MARCH_EXTRAS = tuple(e.name for e in TABLE.ranked() if e.march)
RV32 = 32
# Extensões que põem instruções de 16 bits no código.
_COMPRESSED = frozenset(
    {"zca", "zcb", "zcmp", "zcmt", "zcmop", "zce", "zclsd"}
)
# Grupos de extensões que escolhem a biblioteca: M, Zmmul e as da B.
LIBRARY_CHOICES: tuple[tuple[str, ...], ...] = (
    ("M",),
    ("Zmmul",),
    ("Zba", "Zbb", "Zbs"),
)
# -march que o GCC da imagem assume quando o programa não dá nenhum.
DEFAULT_MARCH = "rv32i"


def extension_names(core: dict[str, Any]) -> set[str]:
    """Junta os nomes em minúsculas das extensões de um bloco.

    Parameters
    ----------
    core : dict of {str: Any}
        O bloco `core`.

    Returns
    -------
    set of str
        Os nomes de `extensions`, com a `Zicsr` que `Zicntr` e `Zihpm`
        implicam.
    """
    listed = cast("list[Any]", core.get("extensions") or [])
    names = {str(item).lower() for item in listed}
    known = [e.name for e in TABLE.ranked() if e.name.lower() in names]
    names |= {name.lower() for name in aliased(known)}
    if names & {name.lower() for name in IMPLYING_ZICSR}:
        names.add("zicsr")
    return names


def _width(core: dict[str, Any]) -> tuple[int, str]:
    """Lê a largura e a letra da base de um bloco.

    Parameters
    ----------
    core : dict of {str: Any}
        O bloco `core`.

    Returns
    -------
    tuple of (int, str)
        32 ou 64, e `i` ou `e`.
    """
    return int(core["xlen"]), str(core["base"]).lower()


def march_of(core: dict[str, Any]) -> str:
    """Escreve o `-march` de um core.

    Parameters
    ----------
    core : dict of {str: Any}
        O bloco `core`, com `xlen`, `base` e `extensions`, os extras na
        lista.

    Returns
    -------
    str
        O valor do `-march`, como `rv32im_zicsr_zicntr`.
    """
    kind, base = _width(core)
    names = extension_names(core)
    spelled = [e.name for e in TABLE.ranked() if e.name.lower() in names]
    kept = canonical(spelled)
    head = f"rv{kind}{base}" + "".join(
        letter for letter, name in LETTERS if name in kept
    )
    # O Zicsr que outra liga sai do nome do perfil e fica no `-march`.
    shown = {name.lower() for name in kept} | (names & {"zicsr"})
    parts = [name.lower() for name in NAME_ORDER if name.lower() in shown]
    parts += [name.lower() for name in MARCH_EXTRAS if name.lower() in names]
    return "_".join([head, *parts])


def abi_of(core: dict[str, Any]) -> str:
    """Escreve o `-mabi` de um core.

    Parameters
    ----------
    core : dict of {str: Any}
        O bloco `core`.

    Returns
    -------
    str
        `ilp32` ou `ilp32e` para 32 bits, `lp64` ou `lp64e` para 64.
    """
    kind, base = _width(core)
    prefix = "ilp32" if kind == RV32 else "lp64"
    return prefix + ("e" if base == "e" else "")


def multilib_of(core: dict[str, Any]) -> str:
    """Nomeia o multilib da picolibc com que um core é ligado.

    Parameters
    ----------
    core : dict of {str: Any}
        O bloco `core`.

    Returns
    -------
    str
        O diretório como o `-print-multi-directory` o escreve, como
        `rv32i_zmmul/ilp32` ou `rv64im_zmmul_zba_zbb_zbs/lp64`. A
        variante do `-march` padrão da imagem, `rv32i`, é a raiz `.`, o
        `M` usa a variante `_zmmul`, qualquer extensão comprimida a `c`
        com `_zca`, e o `B` (ou `Zba`, `Zbb` e `Zbs` juntas) acrescenta
        `_zba_zbb_zbs`, como o compilador as escolhe.
    """
    kind, base = _width(core)
    names = extension_names(core)
    letter = "m" if "m" in names else ""
    # A multiplicação M usa a biblioteca `_zmmul`, a mesma do Zmmul.
    zmmul = "zmmul" in names or bool(letter)
    # A imagem só tem a biblioteca com Zca: Zcb, Zcmp e Zcmt caem nela.
    compressed = bool(names & _COMPRESSED)
    letter += "c" if compressed else ""
    has_b = "b" in names or {"zba", "zbb", "zbs"} <= names
    # A ordem do nome é a do GCC: zmmul, zca e por fim zba_zbb_zbs.
    variant = (
        f"rv{kind}{base}{letter}"
        + ("_zmmul" if zmmul else "")
        + ("_zca" if compressed else "")
        + ("_zba_zbb_zbs" if has_b else "")
    )
    if variant == "rv32i":
        return "."
    return f"{variant}/{abi_of(core)}"


def platform_core(platform: dict[str, Any]) -> dict[str, Any]:
    """Refaz o bloco `core` de uma plataforma carregada.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada, cujos `profile` (ou a substituição de
        `--profile`) e `extras` o bloco `core` derivou.

    Returns
    -------
    dict of {str: Any}
        `xlen`, `base` e `extensions`, os extras incluídos.
    """
    extras = [str(e) for e in cast("list[Any]", platform.get("extras") or [])]
    return legacy_to_core(profile_name(platform), extras)


_SELF_SPEC = "\n*self_spec:\n"


def add_self_spec(text: str, core: dict[str, Any], default_march: str) -> str:
    """Dá a um programa o `-march` do core num arquivo de specs.

    O GCC põe o seu `-march` padrão na linha de comando antes de ler
    qualquer arquivo de specs, então uma spec não distingue uma opção
    ausente da padrão. A regra troca `-march` e `-mabi` só quando o
    `-march` é o padrão do toolchain, que é o que um programa compilado
    sem ele leva; qualquer outro `-march` é mantido.

    Parameters
    ----------
    text : str
        O arquivo de specs. Quando ele já tem um `*self_spec` (o do C++,
        ver `cxx`), a regra vai no fim dessa linha, para o arquivo
        manter uma só seção.
    core : dict of {str: Any}
        O bloco `core`.
    default_march : str
        O `-march` que o toolchain assume sem um.

    Returns
    -------
    str
        O arquivo com a regra.
    """
    rule = (
        f"%{{march={default_march}:%<march=* %<mabi=*"
        f" -march={march_of(core)} -mabi={abi_of(core)}}}"
    )
    if _SELF_SPEC not in text:
        return f"{text}{_SELF_SPEC}{rule}\n"
    head, tail = text.split(_SELF_SPEC, 1)
    line, rest = tail.split("\n", 1)
    return f"{head}{_SELF_SPEC}{line} {rule}\n{rest}"
