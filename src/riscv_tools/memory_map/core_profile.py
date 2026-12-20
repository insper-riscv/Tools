"""O bloco `core` de uma plataforma e o perfil que ele representa.

O YAML da plataforma não nomeia um perfil. Ele descreve o núcleo em um
bloco `core`, e este módulo infere dele o perfil da especificação do
Core (`profiles/matrix.yaml`) e os extras.

```yaml
core:
  xlen: 32          # 32 ou 64 (RV32 ou RV64)
  base: I           # I ou E (32 ou 16 registradores)
  extensions:       # ou `extensions: []`
    - M
    - Zicsr
    - Zihintpause
    - Interrupts
```

As chaves são em minúsculas e os nomes das extensões não diferenciam
maiúsculas. As extensões da especificação (`M`, `Zmmul`, `Zicsr`,
`Zicntr`, `Zihpm`, `Zifencei`, `Zicclsm`, `Zimop` e `Zicond` na matriz
do Core) escolhem o perfil, na ordem canônica do nome dele. As que a
especificação não lista (`Zihintntl`, `Zihintpause`, `Interrupts`,
`Sscofpmf` e `AccessFaults`; também `Zimop` e `Zicond` quando a
especificação não as tem) são os extras, que o `--profile NAME` não
substitui.

`Zicntr` e `Zihpm` implicam `Zicsr` e `M` implica `Zmmul`, então listar
`Zicsr` ao lado de `Zicntr` ou `Zihpm` é aceito e o nome inferido não o
cita. Uma extensão desconhecida ou repetida, uma combinação que a
especificação recusa (`M` com `Zmmul`), a extensão `Q` (nenhum
compilador da imagem a suporta) e um `xlen: 64` sem uma base `rv64` na
especificação são erros. Também são erro `Interrupts` ou `AccessFaults`
sem `Zicsr`, `Zicntr` ou `Zihpm`; o `--profile` substitui a base sob os
extras da plataforma, e esse caso fica a cargo do perfil que ele nomeia.

`profile:` e `extras:` são recusados com o bloco que os substitui.
"""

from pathlib import Path
from typing import Any, cast

from riscv_tools import profiles
from riscv_tools.extensions import TABLE
from riscv_tools.extensions.combine import canonical, closure
from riscv_tools.extensions.trace import trace_problem

EXTRAS = TABLE.extra_names()
OPTIONAL = tuple(e.name for e in TABLE.ranked() if e.optional)
KNOWN = TABLE.matrix_names()
# Extensões que a tabela declara e o núcleo ainda não implementa.
PLANNED = tuple(e.name for e in TABLE.ranked() if e.planned)
# Ordem das extensões da matriz do Core no nome de um perfil.
NAME_ORDER = tuple(e.name for e in TABLE.ranked() if e.matrix and not e.letter)
# Letras que entram no nome da base, na ordem de um perfil.
LETTERS = tuple((e.letter, e.name) for e in TABLE.ranked() if e.letter)
IMPLYING_ZICSR = tuple(
    name for name, implied in TABLE.implications() if implied == "Zicsr"
)
# Os extras que o núcleo só tem com o Zicsr. Ele nunca é ligado por
# causa deles: falta dele é erro.
NEEDS_ZICSR = TABLE.needing("Zicsr")
# Extensão que o GCC da imagem recusa no `-march` (minúsculas).
UNSUPPORTED = "q"
KEYS = ("xlen", "base", "extensions")
# Chaves que o bloco pode ter além das três.
PROFILE_KEY = "riscv_profile"
PARAMETERS_KEY = "parameters"
# Onde a plataforma lida guarda os parâmetros de circuito do bloco.
CORE_PARAMETERS = "core_parameters"
RV32 = 32
TYPES = (RV32, 64)


def _canonical(names: tuple[str, ...]) -> dict[str, str]:
    """Mapeia a grafia minúscula de cada nome para a canônica."""
    return {name.lower(): name for name in names}


def legacy_to_core(profile: str, extras: list[str]) -> dict[str, Any]:
    """Escreve o bloco `core` que um perfil e os extras representam.

    Parameters
    ----------
    profile : str
        O nome do perfil, como `rv32im_zicntr_zihpm`.
    extras : list of str
        Os extras que iam ao lado dele.

    Returns
    -------
    dict of {str: Any}
        `xlen`, `base` e `extensions`: cada letra da cabeça do nome
        depois da base é a extensão dela (`m` é `M`), cada token é uma
        extensão e os extras vêm em seguida.

    Raises
    ------
    ValueError
        Se o nome não começar com `rv32i`, `rv32e`, `rv64i` ou `rv64e`.
    """
    name = profile.lower()
    head, *tokens = name.split("_")
    if head[:4] not in ("rv32", "rv64") or head[4:5] not in ("i", "e"):
        raise ValueError(
            f"profile {profile!r} must start with rv32i, rv32e, rv64i or rv64e"
        )
    letters = head[5:]
    unknown = sorted(set(letters) - {letter for letter, _ in LETTERS})
    if unknown:
        raise ValueError(
            f"profile {profile!r} has unknown letters {''.join(unknown)}"
        )
    known = _canonical(KNOWN + PLANNED + EXTRAS)
    found = [name for letter, name in LETTERS if letter in letters]
    # Um token `no<nome>` diz que a extensão falta, não é outra.
    found += [
        known.get(token, token.capitalize())
        for token in tokens
        if not (token.startswith("no") and token[2:] in known)
    ]
    return {
        "xlen": int(head[2:4]),
        "base": head[4].upper(),
        "extensions": found + [str(extra) for extra in extras],
    }


def _migration(data: dict[str, Any]) -> str:
    """Nomeia o bloco que substitui `profile` e `extras`."""
    profile = str(data.get("profile", "rv32i"))
    extras = [str(e) for e in cast("list[Any]", data.get("extras") or [])]
    try:
        core = legacy_to_core(profile, extras)
    except ValueError:
        return "give a `core` block with `xlen`, `base` and `extensions`"
    listed = ", ".join(core["extensions"]) or "none"
    return (
        f"`profile: {profile}` becomes `core` with xlen {core['xlen']}, "
        f"base {core['base']} and extensions {listed}"
    )


def _keys(core: Any) -> dict[str, Any]:
    """Confere que o bloco é um mapeamento com as três chaves.

    Parameters
    ----------
    core : Any
        O valor de `core`.

    Returns
    -------
    dict of {str: Any}
        O bloco.

    Raises
    ------
    ValueError
        Se não for um mapeamento, tiver `isa` (renomeada `base`) ou
        `type` (renomeada `xlen`), outra chave desconhecida ou não tiver
        uma das três.
    """
    if not isinstance(core, dict):
        raise ValueError("core must be a mapping with xlen, base, extensions")
    block = cast("dict[str, Any]", core)
    if "isa" in block:
        raise ValueError("core.isa: the key is called base")
    if "type" in block:
        raise ValueError("core.type: the key is called xlen")
    optional = (PROFILE_KEY, PARAMETERS_KEY)
    unknown = sorted(
        str(key) for key in block if key not in (*KEYS, *optional)
    )
    if unknown:
        raise ValueError(f"core has unknown keys {unknown}; use {list(KEYS)}")
    missing = [key for key in KEYS if key not in block]
    if missing:
        raise ValueError(f"core.{missing[0]} is required")
    return block


def _read(core: Any, known: dict[str, str]) -> tuple[int, str, list[str]]:
    """Confere o bloco `core` e lê as três chaves.

    Parameters
    ----------
    core : Any
        O valor de `core`.
    known : dict of {str: str}
        As extensões que podem ser listadas, por nome em minúsculas.

    Returns
    -------
    tuple of (int, str, list of str)
        A largura, a letra base (`i` ou `e`) e as extensões na grafia
        canônica, sem o `Zicsr` que `Zicntr` ou `Zihpm` já implicam.

    Raises
    ------
    ValueError
        Se o bloco não for bem formado.
    """
    block = _keys(core)
    kind, base = block["xlen"], str(block["base"]).lower()
    if isinstance(kind, bool) or kind not in TYPES:
        raise ValueError(f"core.xlen must be 32 or 64, not {kind!r}")
    if base not in ("i", "e"):
        raise ValueError(f"core.base must be I or E, not {block['base']!r}")
    return kind, base, _extensions(block["extensions"], known)


def _one(item: Any, known: dict[str, str], found: list[str]) -> str:
    """Lê uma extensão da lista.

    Parameters
    ----------
    item : Any
        A entrada como escrita.
    known : dict of {str: str}
        As extensões que podem ser listadas, por nome em minúsculas.
    found : list of str
        As lidas antes dela.

    Returns
    -------
    str
        A grafia canônica.

    Raises
    ------
    ValueError
        Se a extensão for `Q`, desconhecida ou já listada.
    """
    name = known.get(str(item).lower())
    planned = _canonical(PLANNED).get(str(item).lower())
    if name is None and planned is not None:
        raise ValueError(
            f"core.extensions: {planned} has no hardware in the core"
        )
    if str(item).lower() == UNSUPPORTED:
        raise ValueError(
            "core.extensions: Q is refused, because GCC 16.1.0 does not "
            "support the extension (-march with q is an error, even for "
            "assembly); remove Q from the list"
        )
    if name is None:
        raise ValueError(
            f"core.extensions: unknown extension {item!r}; "
            f"known: {', '.join(known.values())}"
        )
    if name in found:
        raise ValueError(f"core.extensions: {name} is listed twice")
    return name


def _extensions(raw: Any, known: dict[str, str]) -> list[str]:
    """Lê a lista de extensões do bloco.

    Parameters
    ----------
    raw : Any
        O valor de `core.extensions`.
    known : dict of {str: str}
        As extensões que podem ser listadas, por nome em minúsculas.

    Returns
    -------
    list of str
        As extensões, canônicas, na ordem escrita; uma que outra liga
        sai (`Zicsr` ao lado de `Zicntr`) e um grupo completo vira o
        nome dele.

    Raises
    ------
    ValueError
        Se o valor não for uma lista, ou uma extensão for desconhecida
        ou repetida.
    """
    if not isinstance(raw, list):
        raise ValueError("core.extensions must be a list (or [])")
    found: list[str] = []
    for item in cast("list[Any]", raw):
        found.append(_one(item, known, found))
    return canonical(found)


def _require_zicsr(found: list[str]) -> None:
    """Recusa os extras que precisam de `Zicsr` em um bloco sem ele."""
    alone = [name for name in NEEDS_ZICSR if name in found]
    if alone and not {"Zicsr", *IMPLYING_ZICSR} & set(found):
        raise ValueError(
            f"core.extensions: {' and '.join(alone)} "
            f"need{'s' if len(alone) == 1 else ''} Zicsr; add Zicsr (or "
            "Zicntr or Zihpm, which carry it) or remove the extension"
        )


def _require_rules(found: list[str]) -> None:
    """Recusa uma extensão sem o que uma regra da tabela pede."""
    have = closure(found)
    for rule in TABLE.rules:
        # Exigências só de extensões da matriz cabem ao perfil.
        if all(TABLE.get(n).matrix for n in rule.requires):
            continue
        missing = [n for n in rule.requires if n not in have]
        asking = [n for n in rule.when if n in found]
        if asking and missing:
            raise ValueError(
                f"core.extensions: {' and '.join(asking)} "
                f"need{'s' if len(asking) == 1 else ''} "
                f"{' and '.join(missing)}; add it or remove the extension"
            )


def _profile(
    kind: int, base: str, wanted: list[str], spec: profiles.Spec
) -> str:
    """Acha o perfil da especificação para uma base e extensões.

    Parameters
    ----------
    kind : int
        32 ou 64.
    base : str
        `i` ou `e`.
    wanted : list of str
        As extensões que a especificação lista.
    spec : profiles.Spec
        A especificação.

    Returns
    -------
    str
        O nome do perfil.

    Raises
    ------
    ValueError
        Se a especificação não tiver essa base ou recusar a combinação.
    """
    prefix = f"rv{kind}{base}"
    bases = [b.name for b in spec.bases]
    if prefix not in bases:
        what = f"base {base.upper()}" if kind == RV32 else f"type {kind}"
        raise ValueError(
            f"core: {what} needs a base {prefix} in the profile "
            f"specification (it has {', '.join(bases)})"
        )
    chosen = next(b for b in spec.bases if b.name == prefix)
    found = profiles.profile_of(spec, chosen, frozenset(wanted))
    if found is None:
        raise ValueError(
            f"core: the specification refuses {prefix} with "
            f"{', '.join(wanted) or 'no extension'}"
        )
    return found.name


def _plain_name(kind: int, base: str, wanted: list[str], named: bool) -> str:
    """Nomeia o perfil de uma plataforma sem especificação.

    Parameters
    ----------
    kind : int
        32 ou 64.
    base : str
        `i` ou `e`.
    wanted : list of str
        As extensões da especificação do Core.
    named : bool
        False quando o `--profile` substitui o nome, que é então só a
        base.

    Returns
    -------
    str
        A base, as letras das extensões que têm uma (`m` para `M`) e as
        demais extensões na ordem da matriz do Core.
    """
    head = f"rv{kind}{base}"
    if not named:
        return head
    head += "".join(letter for letter, name in LETTERS if name in wanted)
    return "_".join([head, *(n.lower() for n in NAME_ORDER if n in wanted)])


def _split(
    found: list[str], listed: tuple[str, ...]
) -> tuple[list[str], list[str]]:
    """Separa as extensões nas da matriz e nos extras.

    Parameters
    ----------
    found : list of str
        As extensões do bloco.
    listed : tuple of str
        As extensões que a especificação lista.

    Returns
    -------
    tuple of (list of str, list of str)
        As extensões que a especificação lista, que escolhem o perfil, e
        os extras.

    Raises
    ------
    ValueError
        Se uma extensão não estiver em nenhum dos grupos.
    """
    inside = {name.lower() for name in listed}
    wanted = [name for name in found if name.lower() in inside]
    extras = [
        name
        for name in EXTRAS + OPTIONAL
        if name in found and name not in wanted
    ]
    lost = [n for n in found if n not in wanted and n not in extras]
    if lost:
        raise ValueError(
            f"core.extensions: {lost[0]} is not in the specification "
            "of the profiles"
        )
    return wanted, extras


def infer(
    core: Any,
    spec_path: Path | None,
    *,
    check_profile: bool = True,
) -> tuple[str, list[str]]:
    """Infere o perfil e os extras de um bloco `core`.

    Parameters
    ----------
    core : Any
        O bloco `core`.
    spec_path : Path or None
        A especificação dos perfis; None quando a plataforma não tem
        `profiles`, e o nome segue então a ordem da matriz do Core.
    check_profile : bool, optional
        False quando o `--profile` substitui o perfil, então as
        extensões do bloco não precisam formar um perfil da
        especificação.

    Returns
    -------
    tuple of (str, list of str)
        O nome do perfil e os extras, na ordem de `EXTRAS`.

    Raises
    ------
    ValueError
        Se o bloco não for válido (veja o módulo).
    """
    spec = None if spec_path is None else profiles.load_spec(spec_path)
    listed = tuple(e.name for e in spec.extensions) if spec else KNOWN
    known = _canonical(listed + KNOWN + EXTRAS)
    kind, base, found = _read(core, known)
    if check_profile:
        _require_zicsr(found)
        _require_rules(found)
    wanted, extras = _split(found, listed)
    if spec is None:
        return _plain_name(kind, base, wanted, check_profile), extras
    if not check_profile:
        return f"rv{kind}{base}", extras
    return _profile(kind, base, wanted, spec), extras


def _check_trace(chosen: dict[str, str], target: str) -> None:
    """Confere os `DBG_TRACE*` já na leitura da plataforma.

    Os decodificadores de trace leem essas chaves sem gerar o
    `config_pkg`, então tipo, faixa e dependências valem aqui.
    """
    bad = trace_problem(chosen, target)
    if bad:
        raise ValueError(f"core.{PARAMETERS_KEY}: {bad}")


def _parameters(value: Any, target: str) -> dict[str, str]:
    """Lê `core.parameters`, os parâmetros de circuito do núcleo.

    Parameters
    ----------
    value : Any
        O valor como escrito.
    target : str
        O `target` da plataforma.

    Returns
    -------
    dict of {str: str}
        O valor de cada parâmetro, como texto.

    Raises
    ------
    ValueError
        Se não for um mapeamento, nomear um parâmetro que não existe ou
        quebrar uma regra dos parâmetros de trace.
    """
    if not isinstance(value, dict):
        raise ValueError(f"core.{PARAMETERS_KEY} must be a mapping")
    # Um parâmetro sem hardware é lido; o `config_pkg` é que o recusa.
    known = [p.name for p in TABLE.parameters]
    chosen = {
        str(name): str(text)
        for name, text in cast("dict[Any, Any]", value).items()
    }
    unknown = sorted(set(chosen) - set(known))
    if unknown:
        raise ValueError(
            f"core.{PARAMETERS_KEY} has unknown names {unknown}; use {known}"
        )
    _check_trace(chosen, target)
    return chosen


def normalize(
    data: dict[str, Any], platform_file: Path, *, replaced: bool = False
) -> None:
    """Deriva `profile` e `extras` do bloco `core`.

    O resto do Tools lê `profile` e `extras`, então uma plataforma que
    tem o bloco ganha essas duas chaves derivadas dele. Uma plataforma
    que ainda escreve `profile` ou `extras` é recusada.

    Parameters
    ----------
    data : dict of {str: Any}
        A plataforma como lida, alterada no lugar.
    platform_file : Path
        O YAML da plataforma, a que `profiles` é relativo.
    replaced : bool, optional
        True quando o `--profile` substitui o perfil.

    Raises
    ------
    ValueError
        Se a plataforma tiver `profile` ou `extras`, ou o bloco não for
        válido.
    """
    old = [key for key in ("profile", "extras") if key in data]
    if old:
        raise ValueError(
            f"{' and '.join(old)} no longer accepted: {_migration(data)}"
        )
    if "core" not in data:
        return
    ref = data.get("profiles")
    spec = None if ref is None else platform_file.parent / str(ref)
    data["profile"], data["extras"] = infer(
        data["core"], spec, check_profile=not replaced
    )
    block = cast("dict[str, Any]", data["core"])
    if PROFILE_KEY in block:
        data[PROFILE_KEY] = TABLE.riscv_profile(str(block[PROFILE_KEY])).name
    if PARAMETERS_KEY in block:
        data[CORE_PARAMETERS] = _parameters(
            block[PARAMETERS_KEY], str(data.get("target") or "")
        )
