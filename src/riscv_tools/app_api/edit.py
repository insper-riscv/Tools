"""`platform show|apply|check`, que leem e mudam uma plataforma."""

import hashlib
import os
import shutil
import tempfile
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from ruamel.yaml.comments import CommentedMap

from riscv_tools import memory_map
from riscv_tools.app_api import memories, migration, project_files, yaml_doc
from riscv_tools.app_api.auto_base import AUTO, place_automatic
from riscv_tools.app_api.bank_choice import has_banks, place_banks
from riscv_tools.app_api.derive import Derivation, derive
from riscv_tools.app_api.envelope import ApiError, Problem, Reply
from riscv_tools.app_api.problems import Checked, check_platform, problem
from riscv_tools.memory_map.core import peripheral_list
from riscv_tools.memory_map.segments import SEGMENTS_KEY
from riscv_tools.migrate import pending
from riscv_tools.new_project.build import (
    Created,
    generation_steps,
    run_steps,
)
from riscv_tools.new_project.register import PATHS_FILE
from riscv_tools.new_project.target_data import load_target

# A posição do campo em `peripherals.<nome>.<campo>`.
_FIELD = 2


def platform_file(root: Path, relative: str) -> Path:
    """Localiza um arquivo de plataforma dentro do workspace.

    Parameters
    ----------
    root : Path
        A raiz do workspace.
    relative : str
        O arquivo, a partir da raiz.

    Returns
    -------
    Path
        O arquivo.

    Raises
    ------
    ApiError
        `not_found` quando o arquivo não existe no workspace.
    """
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ApiError("not_found", f"no platform file {relative}")
    return path


def revision(text: str) -> str:
    """Nomeia o conteúdo de um arquivo para detectar mudanças nele."""
    return f"sha256:{hashlib.sha256(text.encode()).hexdigest()}"


def _resolved(platform: Path) -> dict[str, Any]:
    """Dá o perfil, as regiões e as janelas de uma plataforma."""
    try:
        loaded = memory_map.load_platform(platform)
    except (ValueError, KeyError, TypeError) as error:
        found = [problem(part) for part in str(error).split("; ")]
        raise ApiError(
            "invalid_platform", "the platform does not load", found
        ) from error
    regions = [
        {
            "name": region["name"],
            "base": f"0x{memory_map.evaluate(region['base']):08X}",
            "size_bytes": memory_map.evaluate(region["size"]),
        }
        for region in loaded.get("regions", [])
    ]
    peripherals = [
        {
            "name": item["name"],
            "kind": item.get("kind"),
            "index": index,
            "base": f"0x{memory_map.evaluate(item['base']):08X}",
            "size_bytes": memory_map.evaluate(item["size"]),
        }
        for index, item in enumerate(peripheral_list(loaded))
    ]
    return {
        "profile": loaded.get("profile"),
        "regions": regions,
        "peripherals": peripherals,
        **memories.memory_map(loaded),
    }


def _board_of(document: dict[str, Any]) -> str | None:
    """Dá a placa de uma plataforma, ou None quando não há."""
    listed = cast("list[Any]", document.get("boards") or [])
    return str(listed[0]) if listed else None


def show(root: Path, relative: str) -> Reply:
    """Descreve um arquivo de plataforma.

    Parameters
    ----------
    root : Path
        A raiz do workspace.
    relative : str
        O arquivo, a partir da raiz.

    Returns
    -------
    Reply
        O documento, a revisão dele, o que ele resolve e, num projeto
        migrado, o que ainda está pendente.
    """
    path = platform_file(root, relative)
    text = path.read_text(encoding="utf-8")
    document = cast("dict[str, Any]", yaml_doc.to_json(yaml_doc.load(text)))
    resolved = _resolved(path)
    ledger = migration.ledger_of(path)
    return Reply(
        {
            "platform": relative,
            "revision": revision(text),
            "target": document.get("target", "fpga"),
            "board": _board_of(document),
            "profile": resolved.pop("profile"),
            "document": document,
            "resolved": resolved,
            "migration": None if ledger is None else ledger.as_json(),
        }
    )


def _stale(root: Path, path: Path, found: Checked) -> list[Problem]:
    """Avisa quando `paths.yaml` já não lista o que o topo pede."""
    text = path.read_text(encoding="utf-8")
    document = cast("dict[str, Any]", yaml_doc.to_json(yaml_doc.load(text)))
    if not project_files.created_here(text) or (
        project_files.requires_update(root, document, found.files) is None
    ):
        return []
    message = (
        f"{PATHS_FILE} does not list what the board top needs; apply writes it"
    )
    return [problem(message, "warning", "requires")]


def check(root: Path, relative: str) -> Reply:
    """Confere um arquivo de plataforma.

    Parameters
    ----------
    root : Path
        A raiz do workspace.
    relative : str
        O arquivo, a partir da raiz.

    Returns
    -------
    Reply
        Se passou e todos os achados.
    """
    path = platform_file(root, relative)
    text = path.read_text(encoding="utf-8")
    found = check_platform(path, root)
    ledger = migration.ledger_of(path)
    problems = [
        *found.problems,
        *_stale(root, path, found),
        *migration.problems(ledger),
    ]
    passed = found.passed and not migration.blocked(ledger)
    return Reply(
        {"revision": revision(text), "passed": passed}, tuple(problems)
    )


@dataclass(frozen=True)
class ApplyRequest:
    """O que foi pedido ao `platform apply`.

    Parameters
    ----------
    changes : tuple of Change
        As operações, em ordem.
    revision : str or None
        A revisão que o app leu, se ele a informar.
    derive : bool
        Se atualiza o que decorre das mudanças.
    dry_run : bool
        Faz tudo menos escrever.
    generate : bool
        Roda a geração depois de escrever.
    resolve : tuple of str
        Itens pendentes de uma migração que o pedido resolve.
    """

    changes: tuple[yaml_doc.Change, ...]
    revision: str | None = None
    derive: bool = True
    dry_run: bool = False
    generate: bool = False
    resolve: tuple[str, ...] = ()


@contextmanager
def _candidate(path: Path, text: str) -> Generator[Path]:
    """Põe o texto novo junto à plataforma, onde os caminhos valem."""
    handle, name = tempfile.mkstemp(
        prefix=".candidate-", suffix=".yaml", dir=path.parent
    )
    candidate = Path(name)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
        candidate.chmod(path.stat().st_mode)
        yield candidate
    finally:
        candidate.unlink(missing_ok=True)


_SIDES = ("instructions", "data")


def _automatic_memories(document: CommentedMap) -> list[tuple[str, int]]:
    """Lista as memórias com `base: auto`, como lado e índice."""
    memory = cast(
        "dict[str, Any]", yaml_doc.to_json(document.get("memory") or {})
    )
    return [
        (side, index)
        for side in _SIDES
        for index, item in enumerate(memory.get(side) or [])
        if isinstance(item, dict)
        and cast("dict[str, Any]", item).get("base") == AUTO
    ]


def _automatic_blocks(document: CommentedMap) -> dict[str, Any]:
    """Dá os periféricos quando algum deles tem `base: auto`.

    Só voltam os blocos que são mapeamentos. A conferência da plataforma
    relata os demais.
    """
    listed: object = yaml_doc.to_json(document.get("peripherals"))
    if not isinstance(listed, dict):
        return {}
    blocks = {
        name: cast("dict[str, Any]", block)
        for name, block in cast("dict[str, object]", listed).items()
        if isinstance(block, dict)
    }
    found = any(block.get("base") == AUTO for block in blocks.values())
    return blocks if found else {}


def _loaded(path: Path, draft: CommentedMap) -> dict[str, Any]:
    """Carrega um rascunho ou nada, quando ele não carrega."""
    with _candidate(path, yaml_doc.dump(draft)) as candidate:
        try:
            return memory_map.load_platform(candidate)
        except ValueError, KeyError, TypeError:
            # O erro aparece na conferência, com a mensagem dela.
            return {}


def _write_base(
    document: CommentedMap, path: tuple[str | int, ...], base: str
) -> None:
    """Escreve o endereço escolhido para `auto`."""
    change = yaml_doc.Change("set", (*path, "base"), base)
    yaml_doc.apply_change(document, change)


def _place_memories(
    document: CommentedMap,
    wanted: list[tuple[str, int]],
    loaded: dict[str, Any],
) -> None:
    """Escreve onde o carregador coloca as memórias sem `base`."""
    segments = cast("dict[str, Any]", loaded.get(SEGMENTS_KEY) or {})
    for side, index in wanted:
        if side not in segments:
            # Sem a chave, a conferência diz o que falta.
            gone = yaml_doc.Change("delete", ("memory", side, index, "base"))
            yaml_doc.apply_change(document, gone)
            continue
        base = memory_map.evaluate(segments[side][index]["base"])
        _write_base(document, ("memory", side, index), f"0x{base:08X}")


def _place_blocks(
    document: CommentedMap,
    blocks: dict[str, Any],
    loaded: dict[str, Any],
) -> None:
    """Dá a cada periférico com `auto` uma janela do seu tamanho."""
    if not blocks:
        return
    sizes = {
        str(item["name"]): int(item.get("size", 0))
        for item in (peripheral_list(loaded) if loaded else [])
    }
    for name, base in place_automatic(blocks, sizes).items():
        _write_base(document, ("peripherals", name), base)


def _place_automatic(path: Path, document: CommentedMap) -> None:
    """Troca cada `base: auto` pelo endereço que o Tools escolhe.

    Uma memória vai para onde o carregador põe uma sem `base`, e um
    periférico fica com a primeira janela livre do seu tamanho.
    """
    wanted = _automatic_memories(document)
    blocks = _automatic_blocks(document)
    if not wanted and not blocks:
        return
    draft = yaml_doc.load(yaml_doc.dump(document))
    for side, index in wanted:
        del draft["memory"][side][index]["base"]
    for name in blocks:
        block: Any = draft["peripherals"][name]
        if block.get("base") == AUTO:
            block["base"] = "0x0"
    loaded = _loaded(path, draft)
    _place_memories(document, wanted, loaded)
    _place_blocks(document, blocks, loaded)


#: O que cada seção pode ser, além de ausente.
_SHAPES: tuple[tuple[str, tuple[type, ...], str], ...] = (
    ("core", (dict,), "a mapping"),
    ("interrupts", (dict,), "a mapping"),
    ("memory", (dict,), "a mapping"),
    ("memory.instructions", (list,), "a list"),
    ("memory.data", (list,), "a list"),
    ("peripherals", (dict, list), "a mapping"),
)


def _require_shapes(document: dict[str, Any]) -> None:
    """Recusa uma seção de outro tipo, antes de qualquer conta."""
    for name, kinds, wanted in _SHAPES:
        found: object = document
        for key in name.split("."):
            found = (
                cast("dict[str, object]", found).get(key)
                if isinstance(found, dict)
                else None
            )
        if found is not None and not isinstance(found, kinds):
            raise ApiError("invalid_request", f"{name} must be {wanted}")


def _changed(
    root: Path, path: Path, request: ApplyRequest
) -> tuple[str, list[list[str]]]:
    """Aplica as mudanças ao texto de um arquivo de plataforma."""
    document = yaml_doc.load(path.read_text(encoding="utf-8"))
    before = cast("dict[str, Any]", yaml_doc.to_json(document))
    for change in request.changes:
        yaml_doc.apply_change(document, change)
    _require_shapes(before)
    _require_shapes(document)
    _place_automatic(path, document)
    place_banks(document)
    derived: list[list[str]] = []
    if request.derive:
        target = load_target(root, str(before.get("target", "fpga")))
        touched = tuple(change.path for change in request.changes)
        derived = derive(Derivation(document, before, touched, target))
    return yaml_doc.dump(document), derived


def _staged(target: Path, text: str) -> Path:
    """Escreve o novo texto ao lado do arquivo, com o mesmo modo."""
    handle, name = tempfile.mkstemp(
        prefix=f".{target.name}.", dir=target.parent
    )
    os.close(handle)
    staged = Path(name)
    try:
        staged.write_text(text, encoding="utf-8")
        if target.is_file():
            shutil.copymode(target, staged)
        else:
            staged.chmod(0o644)
    except BaseException:
        staged.unlink()
        raise
    return staged


def write_files(files: Mapping[Path, str]) -> None:
    """Substitui vários arquivos só depois de escrever todos.

    Parameters
    ----------
    files : Mapping of Path to str
        O novo texto de cada arquivo.

    Raises
    ------
    OSError
        Um arquivo não pode ser escrito, e todos mantêm o texto antigo.
    """
    staged: list[tuple[Path, Path]] = []
    try:
        for path, text in files.items():
            target = path.resolve()
            staged.append((_staged(target, text), target))
        for new, target in staged:
            new.replace(target)
    finally:
        for new, _ in staged:
            new.unlink(missing_ok=True)


def _write(root: Path, path: Path, new: str, found: Checked) -> list[str]:
    """Escreve a plataforma e os arquivos que decorrem dela."""
    document = cast("dict[str, Any]", yaml_doc.to_json(yaml_doc.load(new)))
    old = yaml_doc.load(path.read_text(encoding="utf-8"))
    switched = has_banks(document) != has_banks(
        cast("dict[str, Any]", yaml_doc.to_json(old))
    )
    files: dict[Path, str] = {path: new}
    if project_files.created_here(new):
        paths = project_files.requires_update(root, document, found.files)
        if paths is not None:
            files[root / PATHS_FILE] = paths
        config = project_files.config_update(
            path, root.resolve(), document, switched=switched
        )
        if config is not None:
            files[path.parent / "config.yaml"] = config
        boot = project_files.boot_memory_update(path, document, switched)
        if boot is not None:
            files[path.parent / project_files.BOOT_SOURCE] = boot
    write_files(files)
    return [
        target.resolve().relative_to(root.resolve()).as_posix()
        for target in files
    ]


def _generate(root: Path, relative: str, board: str | None) -> None:
    """Roda a geração de uma plataforma que foi escrita."""
    created = Created(Path(relative).parent, ())
    try:
        run_steps(root, generation_steps(root, created, board or ""))
    except RuntimeError as error:
        raise ApiError("generation_failed", str(error)) from error


def _settle(
    root: Path,
    relative: str,
    request: ApplyRequest,
    ledger: pending.Ledger | None,
) -> tuple[list[str], list[Problem]]:
    """Registra o que falta e gera quando nada impede.

    Returns
    -------
    tuple of (list of str, list of Problem)
        O arquivo de pendências, quando escrito, e por que a geração
        espera.
    """
    path = platform_file(root, relative)
    written: list[str] = []
    if ledger is not None:
        file = pending.write(path, ledger).resolve()
        written.append(file.relative_to(root.resolve()).as_posix())
    if not request.generate:
        return written, []
    if migration.blocked(ledger):
        message = "the hardware waits for the pending items of the migration"
        return written, [Problem("warning", message, migration.CODE)]
    document = yaml_doc.to_json(
        yaml_doc.load(path.read_text(encoding="utf-8"))
    )
    _generate(root, relative, _board_of(cast("dict[str, Any]", document)))
    return written, []


def apply(root: Path, relative: str, request: ApplyRequest) -> Reply:
    """Muda um arquivo de plataforma sem perder os comentários.

    Parameters
    ----------
    root : Path
        A raiz do workspace.
    relative : str
        O arquivo, a partir da raiz.
    request : ApplyRequest
        As mudanças e como fazê-las.

    Returns
    -------
    Reply
        O novo documento e o que foi escrito.

    Raises
    ------
    ApiError
        `stale_revision` quando o arquivo mudou desde que o app o leu;
        `check_failed`, com os achados, quando o resultado tem erros, e
        então nada é escrito.
    """
    path = platform_file(root, relative)
    text = path.read_text(encoding="utf-8")
    if request.revision not in (None, revision(text)):
        raise ApiError("stale_revision", f"{relative} changed; read it again")
    new, derived = _changed(root, path, request)
    changed = [change.path for change in request.changes]
    ledger = migration.after(path, request.resolve, changed)
    with _candidate(path, new) as candidate:
        found = check_platform(candidate, root)
    if not found.passed:
        raise ApiError("check_failed", "the result has errors", found.problems)
    document = cast("dict[str, Any]", yaml_doc.to_json(yaml_doc.load(new)))
    written: list[str] = []
    waiting: list[Problem] = []
    if not request.dry_run:
        written = _write(root, path, new, found)
        recorded, waiting = _settle(root, relative, request, ledger)
        written += recorded
    return Reply(
        {
            "applied": not request.dry_run,
            "revision": revision(new),
            "document": document,
            "derived": derived,
            "files": written,
            "pending": migration.items(ledger),
        },
        (*found.problems, *waiting),
    )
