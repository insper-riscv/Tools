"""Confere e reescreve o que sai da tabela de extensões.

As fontes de uma extensão são os arquivos da pasta dela em `src/`: os
pacotes de constantes (`*_consts.vhd`) entram no componente
`constants` e os demais no componente da extensão.
"""

import re
from collections.abc import Callable
from functools import partial
from pathlib import Path

from riscv_tools.extensions.blocks import (
    merged,
    replace_flow_list,
    replace_lines,
    replace_region,
)
from riscv_tools.extensions.parameters import (
    assert_lines,
    declaration_lines,
)
from riscv_tools.extensions.table import SECTIONS, TABLE, Extension, Table
from riscv_tools.extensions.vhdl import (
    constant_of,
    declarations,
    isa_string_lines,
    misa_lines,
    profile_asserts,
    rule_asserts,
)
from riscv_tools.vhdl_sort.core import dependency_sorted

Edit = Callable[[str], str]
_PROFILE_ITEM = r"  - src/"


def _folders(table: Table) -> list[str]:
    """Pastas de extensão, na ordem de um perfil."""
    return [e.folder for e in table.ranked() if e.folder]


def _vhdl(root: Path, folder: str, *, consts: bool) -> list[str]:
    """Arquivos `.vhd` de uma pasta: os de constantes ou os demais."""
    files = sorted((root / "src" / folder).glob("*.vhd"))
    return [
        f"src/{folder}/{f.name}"
        for f in files
        if f.name.endswith(("_consts.vhd", "_pkg.vhd")) == consts
    ]


def _all_vhdl(root: Path, table: Table, *, consts: bool) -> list[str]:
    """Os arquivos de todas as pastas de extensão."""
    return [
        name
        for folder in _folders(table)
        for name in _vhdl(root, folder, consts=consts)
    ]


def _in_folders(table: Table) -> Callable[[str], bool]:
    """Diz se uma linha ou um item cita uma pasta de extensão."""
    folders = _folders(table)
    return lambda item: any(f"src/{f}/" in item for f in folders)


def _list_block(
    text: str, anchor: str, wanted: list[str], table: Table
) -> str:
    """Sincroniza um bloco `- caminho` de YAML."""

    def update(current: list[str]) -> list[str]:
        indent = current[0][: current[0].index("-")]
        lines = [f"{indent}- {name}" for name in wanted]
        return merged(current, lines, _in_folders(table))

    return replace_lines(text, anchor, r"\s+- \S+\.vhd$", update)


def _component(name: str, requires: list[str], sources: list[str]) -> str:
    """Escreve um componente novo de `provides`."""
    listed = "".join(f"\n      - {s}" for s in sources)
    needs = ", ".join(requires)
    return f"  {name}:\n    requires: [{needs}]\n    sources:{listed}\n"


def _components(text: str, root: Path, table: Table) -> str:
    """Cria ou atualiza o componente de cada pasta com VHDL."""
    for row in table.ranked():
        sources = _vhdl(root, row.folder, consts=False) if row.folder else []
        if not sources:
            continue
        # Uma pasta sem VHDL neste repositório não tem componente,
        # e não pode ser exigida. Um nome com `/` é de outro.
        uses = [
            u for u in row.uses if "/" in u or _vhdl(root, u, consts=False)
        ]
        requires = ["constants", *uses]
        anchor = rf"^  {re.escape(row.folder)}:$"
        if not re.search(anchor, text, re.MULTILINE):
            block = _component(row.folder, requires, sources)
            text = text.replace("\n  trace:\n", f"\n{block}  trace:\n", 1)
            continue
        text = _list_block(text, anchor, sources, table)
        text = update_requires(text, anchor, partial(_same, requires))
    return text


def _same(wanted: list[str], current: list[str]) -> list[str]:
    """Mantém a lista de hoje quando ela tem os mesmos itens."""
    return current if set(current) == set(wanted) else wanted


def _shared_requires(text: str, root: Path, table: Table) -> str:
    """Faz a pasta sem linha exigir as pastas de extensão dela."""
    for shared, needed in table.shared_folders:
        anchor = rf"^  {re.escape(shared)}:$"
        present = [n for n in needed if _vhdl(root, n, consts=False)]
        if present and re.search(anchor, text, re.MULTILINE):
            add = partial(merged, wanted=present, managed=_unmanaged)
            text = update_requires(text, anchor, add)
    return text


def _unmanaged(_: str) -> bool:
    """Diz que nenhum item sai da lista, só entram os que faltam."""
    return False


def update_requires(
    text: str, anchor: str, update: Callable[[list[str]], list[str]]
) -> str:
    """Atualiza o `requires: [...]` do componente da âncora.

    Parameters
    ----------
    text : str
        O `paths.yaml`.
    anchor : str
        A expressão que casa a linha do nome do componente.
    update : callable
        Recebe a lista de hoje e devolve a nova.

    Returns
    -------
    str
        O texto com a lista nova.

    Raises
    ------
    ValueError
        Sem a linha do componente, ou sem `requires:` no bloco dele.
    """
    found = re.search(anchor, text, re.MULTILINE)
    if found is None:
        raise ValueError(f"no line matches {anchor!r}")
    # O bloco acaba na primeira linha que não entra mais que o nome.
    name = found.group(0)
    indent = len(name) - len(name.lstrip())
    after = re.compile(rf"^ {{0,{indent}}}\S", re.MULTILINE)
    following = after.search(text, found.end())
    limit = following.start() if following else len(text)
    start = text.find("requires:", found.end(), limit)
    if start < 0:
        raise ValueError(f"no requires: in the component of {anchor!r}")
    end = text.index("\n", start)
    line = replace_flow_list(text[start:end], update)
    return text[:start] + line + text[end:]


def _core_requires(root: Path, table: Table, current: list[str]) -> list[str]:
    """Componentes do `core`: as extensões que nenhuma outra pasta usa."""
    used = {name for e in table.extensions for name in e.uses}
    used |= {name for _, needed in table.shared_folders for name in needed}
    wanted = [
        f
        for f in _folders(table)
        if f not in used and _vhdl(root, f, consts=False)
    ]
    folders = set(_folders(table))
    return merged(current, wanted, lambda name: name in folders)


def _boot_order(root: Path, table: Table) -> list[str]:
    """Pastas com fragmento de boot, na ordem de inclusão."""
    rows = sorted(
        (e for e in table.extensions if e.boot), key=lambda e: e.boot
    )
    found = [
        e.folder
        for e in rows
        if (root / "src" / e.folder / "boot.inc").is_file()
    ]
    if not found:
        raise ValueError(f"no boot.inc under {root}/src: missing submodule?")
    return found


def _paths_yaml(root: Path, table: Table, text: str) -> str:
    """Atualiza os componentes e as listas do `paths.yaml` do Core."""
    matrix = table.matrix_names()
    names = list(dict.fromkeys([*_folders(table), *matrix]))
    line = re.search(r"^  identifier_folders: .*$", text, re.MULTILINE)
    if line is not None:
        new = replace_flow_list(
            line.group(0),
            lambda now: merged(now, names, lambda _: False),
        )
        text = text.replace(line.group(0), new, 1)
    text = _components(text, root, table)
    text = _shared_requires(text, root, table)
    text = _list_block(
        text, r"^  constants:$", _all_vhdl(root, table, consts=True), table
    )
    update = partial(_core_requires, root, table)
    text = update_requires(text, r"^  core:$", update)
    boot = [f"      - src/{f}/boot.inc" for f in _boot_order(root, table)]
    return replace_lines(
        text, r"^  boot:$", r"\s+- \S+boot\.inc$", lambda _: boot
    )


def _profile(root: Path, table: Table, text: str) -> str:
    """Atualiza as fontes de um perfil, em ordem de dependência."""
    wanted = [
        *_all_vhdl(root, table, consts=True),
        *_all_vhdl(root, table, consts=False),
    ]
    lines = [f"  - {name}" for name in wanted]

    def update(current: list[str]) -> list[str]:
        new = merged(current, lines, _in_folders(table))
        names = [line.removeprefix("  - ") for line in new]
        ordered = dependency_sorted([root / n for n in names])
        return [f"  - {p.relative_to(root)}" for p in ordered]

    return replace_lines(text, r"^sources:$", _PROFILE_ITEM, update)


def _entry(table: Table, row: Extension) -> str:
    """Escreve a linha de uma extensão na matriz de perfis."""
    generic = row.constant
    entry = f"name: {row.name + ',':<10}config_key: {generic}"
    if row.letter:
        entry += f",  base_letter: {row.letter}"
    if row.implies:
        keys = [table.get(n).constant for n in row.implies]
        pad = " " * max(0, len("ISA_ZICNTR") - len(generic))
        if not row.letter:
            entry = entry.replace(generic, f"{generic},{pad}", 1)
            entry += f" implies: [{', '.join(keys)}]"
        else:
            entry += f", implies: [{', '.join(keys)}]"
    if row.group:
        entry += ", group: true"
    return f"  - {{{entry}}}"


def _matrix(table: Table, text: str) -> str:
    """Escreve as extensões e as exclusões da matriz de perfis."""
    entries = [
        _entry(table, row)
        for row in table.ranked()
        if row.matrix and not row.planned
    ]
    text = replace_lines(
        text, r"^extensions:$", r"  - \{name:", lambda _: entries
    )
    listed = set(table.matrix_names())
    pairs = [
        f"  - [{implied}, {name}]"
        for name, implied in table.implications()
        if {name, implied} <= listed
    ]
    return replace_lines(
        text,
        r"^mutually_exclusive:$",
        r"  - \[",
        partial(_same_pairs, pairs),
    )


def _same_pairs(wanted: list[str], current: list[str]) -> list[str]:
    """Mantém os pares de hoje se dizem o mesmo, em qualquer ordem."""

    def pairs(lines: list[str]) -> set[frozenset[str]]:
        return {frozenset(re.findall(r"\w+", line)) for line in lines}

    return current if pairs(current) == pairs(wanted) else wanted


def _decoders(root: Path, table: Table) -> list[str]:
    """Arquivos de decodificador das extensões."""
    return [
        name
        for name in _all_vhdl(root, table, consts=False)
        if name.endswith("_decode.vhd")
    ]


def _hub_constants(root: Path, table: Table) -> list[str]:
    """Constantes das extensões que o `decode_hub` decodifica."""
    folders = {name.split("/")[1] for name in _decoders(root, table)}
    rows = [e for e in table.ranked() if e.folder in folders]
    implied = {n for e in rows for n in e.implies}
    return [
        e.constant for e in table.ranked() if e in rows or e.name in implied
    ]


def _netlist(root: Path, table: Table, text: str) -> str:
    """Atualiza os decodificadores da prova do `decode_hub`."""
    sources = [
        f'    SRC / "{name.removeprefix("src/")}",'
        for name in _decoders(root, table)
    ]
    folders = _folders(table)
    text = replace_lines(
        text,
        r"^HUB_SOURCES = \($",
        r"    SRC / ",
        lambda now: merged(
            now, sources, lambda line: any(f'"{f}/' in line for f in folders)
        ),
    )
    switches = [
        f'    "-g{c.lower()}=true",' for c in _hub_constants(root, table)
    ]
    return replace_lines(
        text,
        r"^HUB_EXTENSIONS = \($",
        r'    "-g',
        lambda now: merged(now, switches, lambda _: True),
    )


def _configs(root: Path, table: Table, text: str) -> str:
    """Atualiza a variante `all_decoders` das provas e dos testes."""
    line = re.search(r"^all_decoders: (.*)$", text, re.MULTILINE)
    if line is None:
        raise ValueError("no all_decoders variant")
    wanted = [f"{c}=true" for c in _hub_constants(root, table)]
    items = merged(line.group(1).split(), wanted, lambda _: True)
    return text.replace(line.group(0), f"all_decoders: {' '.join(items)}", 1)


def _includes(folders: list[str], text: str) -> str:
    """Escreve os `#include` de boot, na ordem da tabela.

    Cada bloco seguido é reescrito com o próprio prefixo, porque o
    arquivo pode ter um por ramo de um `#if`.
    """
    line = r'#include "[^"\n]*boot\.inc"'

    def rewrite(block: re.Match[str]) -> str:
        first = block.group(0).split('"')[1]
        prefix = first.rsplit("/", 2)[0]
        prefix = f"{prefix}/" if "/src" in prefix or prefix == "src" else ""
        return "\n".join(f'#include "{prefix}{f}/boot.inc"' for f in folders)

    new, found = re.subn(
        rf"^{line}(?:\n{line})*$", rewrite, text, flags=re.MULTILINE
    )
    if not found:
        raise ValueError("no boot.inc include")
    return new


def _config_pkg(table: Table, text: str) -> str:
    """Atualiza os trechos gerados do `config_pkg` padrão."""
    for section in SECTIONS:
        body = declarations(
            table,
            section,
            constant_of,
            lambda row: str(row.default).lower(),
        )
        text = replace_region(text, section, body)
    text = replace_region(
        text, "isa_string", isa_string_lines(table, constant_of)
    )
    text = replace_region(text, "rules", rule_asserts(table, constant_of))
    body = declaration_lines(table.parameters, {})
    text = replace_region(text, "parameters", body)
    body = assert_lines(table.parameters, table.parameter_rules)
    text = replace_region(text, "parameter_rules", body)
    # Os asserts de perfil só cabem no pacote que declara ISA_PROFILE.
    if not re.search(r"constant\s+ISA_PROFILE\b", text):
        return text
    body = profile_asserts(table, constant_of, "RV64", "RVE")
    return replace_region(text, "profiles", body)


def _core_edits(root: Path, table: Table) -> dict[str, Edit]:
    """Os arquivos do Core e o que cada um recebe."""
    edits: dict[str, Edit] = {
        "paths.yaml": partial(_paths_yaml, root, table),
        "profiles/matrix.yaml": partial(_matrix, table),
        "formal/netlist.py": partial(_netlist, root, table),
        "formal/configs.yaml": partial(_configs, root, table),
        "tests/boot/check.S": partial(_includes, _boot_order(root, table)),
        "src/Zicsr/csr_value_consts.vhd": lambda text: replace_region(
            text, "misa", misa_lines(table)
        ),
    }
    for path in sorted((root / "profiles").glob("rv*.yaml")):
        edits[f"profiles/{path.name}"] = partial(_profile, root, table)
    return edits


def _platform_edits(root: Path, table: Table) -> dict[str, Edit]:
    """Os arquivos do Platform e o que cada um recebe."""
    core = next(
        (p for p in (root / "Core", root / "submodules/Core") if p.is_dir()),
        root / "Core",
    )
    return {
        "src/boot/boot_core.S": partial(_includes, _boot_order(core, table))
    }


def edits_of(root: Path, table: Table = TABLE) -> dict[str, Edit]:
    """Lista os arquivos do repositório que saem da tabela.

    Parameters
    ----------
    root : Path
        A raiz do repositório, com o `paths.yaml`.
    table : Table, optional
        A tabela; por padrão a do pacote.

    Returns
    -------
    dict of {str: callable}
        Por caminho relativo, a função que atualiza o texto.

    Raises
    ------
    ValueError
        Quando o repositório não tem nada gerado pela tabela.
    """
    manifest = root / "paths.yaml"
    found = re.search(
        r"^repository:\s*(\S+)", manifest.read_text("utf-8"), re.MULTILINE
    )
    name = found.group(1) if found else ""
    if name == "Common-Components":
        return {"src/config_pkg.vhd": partial(_config_pkg, table)}
    if name == "Core":
        return _core_edits(root, table)
    if name == "Platform":
        return _platform_edits(root, table)
    raise ValueError(f"nothing comes from the extension table in {name!r}")


def sync(
    root: Path, table: Table = TABLE, *, write: bool = False
) -> list[str]:
    """Compara o repositório com a tabela e, se pedido, reescreve.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    table : Table, optional
        A tabela; por padrão a do pacote.
    write : bool, optional
        Grava os arquivos desatualizados.

    Returns
    -------
    list of str
        Os arquivos que estavam desatualizados.
    """
    stale: list[str] = []
    for name, edit in edits_of(root, table).items():
        path = root / name
        text = path.read_text("utf-8")
        new = edit(text)
        if new != text:
            stale.append(name)
            if write:
                path.write_text(new, "utf-8")
    return stale
