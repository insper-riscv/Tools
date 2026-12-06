"""Monta o projeto novo numa pasta vazia."""

from contextlib import suppress
from pathlib import Path
from typing import Any, cast

from riscv_tools.app_api import project_files, yaml_doc
from riscv_tools.app_api.bank_choice import follow_boot_memory, has_banks
from riscv_tools.app_api.envelope import Problem
from riscv_tools.app_api.problems import check_platform
from riscv_tools.memory_map import write_all
from riscv_tools.migrate import clocks, memories, peripherals, video
from riscv_tools.migrate.config import Side, migrate_config
from riscv_tools.migrate.context import Context, load_context
from riscv_tools.migrate.draft import Draft
from riscv_tools.migrate.files import (
    adapt_applications,
    applications,
    copy_platform,
    copy_project,
)
from riscv_tools.migrate.origin import Origin
from riscv_tools.migrate.pending import Ledger, Pending, keep, write
from riscv_tools.migrate.programs import carry_programs, program_folders
from riscv_tools.migrate.repair import settle
from riscv_tools.migrate.workspace import reports
from riscv_tools.new_project.build import SOC
from riscv_tools.new_project.config_text import boot_memory_text
from riscv_tools.new_project.fetch import WORKSPACE_FOLDER
from riscv_tools.new_project.platform_text import REPOSITORY, Layout
from riscv_tools.new_project.readme import write_readme
from riscv_tools.new_project.register import (
    PATHS_FILE,
    NewComponent,
    new_paths,
    register_paths,
)
from riscv_tools.project import Manifest, write_launcher, write_manifest

PLATFORM_FILE = "platform.yaml"
CONFIG_FILE = "config.yaml"
BOOT_SOURCE = project_files.BOOT_SOURCE
# O que o Tools escreve ao lado da plataforma, além do que `generate`
# lista.
_GENERATED = (
    "config_pkg.vhd",
    "migration.yaml",
    "runtime/boot_config.h",
    "runtime/boot_memory.ld",
    "runtime/flash_banks.h",
    "runtime/memory_map.h",
    "runtime/rv32im-fpga.specs",
    "runtime/rv32im-fpga-bank-a.specs",
    "runtime/rv32im-fpga-bank-b.specs",
)


def _json(text: str) -> dict[str, Any]:
    """Lê um YAML como JSON."""
    return cast("dict[str, Any]", yaml_doc.to_json(yaml_doc.load(text)))


def _generated(document: dict[str, Any], folder: str) -> list[Path]:
    """Lista o que a geração escreve na pasta da plataforma."""
    entries: list[Any] = []
    section = cast("dict[str, Any]", document.get("generate") or {})
    for value in section.values():
        listed = cast("list[Any]", value) if isinstance(value, list) else None
        entries += [value] if listed is None else listed
    paths = [
        str(cast("dict[str, Any]", entry).get("path", ""))
        for entry in entries
        if isinstance(entry, dict)
    ]
    inside = [
        Path(path).relative_to(folder)
        for path in paths
        if Path(path).is_relative_to(folder)
    ]
    return [*inside, *(Path(name) for name in _GENERATED)]


class Build:
    """O projeto novo enquanto é montado.

    Parameters
    ----------
    origin : Origin
        O projeto original.
    board : str
        A placa.
    target : Path
        A pasta nova.
    """

    def __init__(self, origin: Origin, board: str, target: Path) -> None:
        self.origin = origin
        self.board = board
        self.target = target
        self.workspace = target / WORKSPACE_FOLDER
        self.context: Context
        self.layout: Layout
        self.problems: tuple[Problem, ...] = ()
        self.document: dict[str, Any] = {}

    @property
    def folder(self) -> Path:
        """A pasta da plataforma nova."""
        return self.workspace / self.layout.folder

    @property
    def platform(self) -> Path:
        """O `platform.yaml` novo."""
        return self.folder / PLATFORM_FILE

    @property
    def old_layout(self) -> Layout:
        """Onde a plataforma original fica."""
        return Layout(self.context.source.family, self.origin.slug)

    def _draft(self) -> Draft:
        """Parta do original, com a pasta e a placa novas."""
        old = f"{self.origin.folder.as_posix()}/"
        draft = Draft(self.origin.text.replace(old, f"{self.layout.folder}/"))
        draft.set(("boards",), [self.board])
        if draft.value("board") is not None:
            draft.set(("board",), "auto")
        top = f"{REPOSITORY}/{self.layout.board_component}"
        if draft.value("top") not in (None, top):
            draft.add(
                Pending(
                    "top",
                    f"the top {draft.value('top')} was replaced by {top}",
                    ("top",),
                    "warning",
                    (keep(f"keep {top}"),),
                )
            )
        draft.set(("top",), top)
        return draft

    def _register(self) -> None:
        """Registra os componentes da plataforma em `paths.yaml`."""
        path = self.workspace / PATHS_FILE
        text = (
            path.read_text(encoding="utf-8")
            if path.is_file()
            else new_paths(REPOSITORY)
        )
        layout = self.layout
        sources = (
            f"{layout.folder}/config_pkg.vhd",
            f"{layout.folder}/{layout.package}.vhd",
        )
        components = (
            NewComponent(
                layout.map_component, ("Common-Components/utils",), sources
            ),
            NewComponent(layout.board_component, (SOC, layout.map_component)),
        )
        path.write_text(register_paths(text, components), encoding="utf-8")

    def _memory_map(self) -> None:
        """Gera os arquivos do mapa, que a conferência compara.

        Um mapa inválido não gera; a conferência diz por quê.
        """
        with suppress(ValueError, OSError, KeyError, TypeError):
            write_all(self.platform, self.workspace)

    def _check(self, text: str) -> tuple[Problem, ...]:
        """Grava a plataforma nova e a confere."""
        self.platform.write_text(text, encoding="utf-8")
        self.document = _json(text)
        self._memory_map()
        found = check_platform(self.platform, self.workspace)
        requires = project_files.requires_update(
            self.workspace, self.document, found.files
        )
        if requires is not None:
            (self.workspace / PATHS_FILE).write_text(requires, "utf-8")
            found = check_platform(self.platform, self.workspace)
        self.problems = found.problems
        return found.problems

    def hardware(self) -> Draft:
        """Escreve a plataforma nova e acerta o que a placa pede."""
        self.context = load_context(
            self.workspace, self.origin.board, self.board
        )
        self.layout = Layout(self.context.board.family, self.origin.slug)
        draft = self._draft()
        memories.adapt(self.context, draft)
        clocks.adapt(self.context, draft)
        peripherals.adapt(self.context, draft, self.origin.loaded)
        video.adapt(self.context, draft)
        self.folder.mkdir(parents=True)
        self._register()
        settle(self.context, draft, self._check)
        return draft

    def _boot_memory(self) -> list[Pending]:
        """Leva o `boot_memory.S`, que a pessoa pode ter mudado."""
        old = self.origin.workspace / self.origin.folder / BOOT_SOURCE
        if not old.is_file():
            return []
        text = old.read_text(encoding="utf-8")
        before = has_banks(self.origin.document)
        written = boot_memory_text(self.origin.slug, banks=before)
        new = follow_boot_memory(text, has_banks(self.document))
        target = self.folder / BOOT_SOURCE
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(new, encoding="utf-8")
        if text == written:
            return []
        return [
            Pending(
                "boot_memory",
                f"your {BOOT_SOURCE} was carried; check that it holds on "
                "the new board",
                severity="warning",
                options=(keep("seen"),),
            )
        ]

    def _config(self) -> list[Pending]:
        """Escreve o `config.yaml` novo, quando o original tem um."""
        old = self.origin.workspace / self.origin.folder / CONFIG_FILE
        if not old.is_file():
            return []
        text, found = migrate_config(
            old.read_text(encoding="utf-8"),
            Side(self.context.source, self.old_layout, self.origin.document),
            Side(self.context.board, self.layout, self.document),
        )
        (self.folder / CONFIG_FILE).write_text(text, encoding="utf-8")
        return found

    def _platform_files(self) -> list[Pending]:
        """Leva os arquivos que a pessoa pôs na pasta da plataforma."""
        source = self.origin.workspace / self.origin.folder
        skip = [
            *_generated(self.origin.document, self.origin.folder.as_posix()),
            Path(PLATFORM_FILE),
            Path(CONFIG_FILE),
            Path(BOOT_SOURCE),
        ]
        copied = copy_platform(source, self.folder, skip)
        if not copied:
            return []
        return [
            Pending(
                "platform_files",
                "files of the platform folder were carried as they were: "
                f"{', '.join(copied)}",
                severity="warning",
                options=(keep("seen"),),
            )
        ]

    def _project_files(self) -> list[Pending]:
        """Copia as aplicações e escreve os arquivos do projeto."""
        origin = self.origin
        kept = copy_project(origin.project, self.target, origin.manifest.repo)
        name = origin.manifest.name
        write_manifest(
            self.target,
            Manifest(
                name,
                origin.manifest.slug,
                self.board,
                WORKSPACE_FOLDER,
                self.layout.folder,
            ),
        )
        write_launcher(self.target)
        if not kept:
            write_readme(
                self.target,
                "pt",
                {
                    "title": name,
                    "slug": origin.manifest.slug,
                    "board": self.board,
                    "repo": WORKSPACE_FOLDER,
                    "platform": self.layout.folder,
                },
            )
        return adapt_applications(
            origin.project,
            self.target,
            (
                Path(origin.manifest.repo) / origin.folder / CONFIG_FILE,
                Path(WORKSPACE_FOLDER) / self.layout.folder / CONFIG_FILE,
            ),
        )

    def files(self) -> list[Pending]:
        """Leva tudo o que não é a plataforma e relata o que ficou."""
        old = self.old_layout
        programs = program_folders(
            self.origin.workspace,
            self.origin.workspace / self.origin.folder / CONFIG_FILE,
        )
        return [
            *self._config(),
            *self._boot_memory(),
            *self._platform_files(),
            *self._project_files(),
            *carry_programs(self.origin.workspace, self.workspace, programs),
            *reports(
                self.origin.workspace,
                self.workspace,
                self.origin.folder,
                (old.map_component, old.board_component),
                programs,
            ),
        ]

    def carried(self) -> dict[str, Any]:
        """Resume o que o projeto novo tem."""
        memory = cast("dict[str, Any]", self.document.get("memory") or {})
        core = cast("dict[str, Any]", self.document.get("core") or {})
        return {
            "extensions": core.get("extensions") or [],
            "memories": [
                {"side": side, "type": s.get("type"), "size": s.get("size")}
                for side in memories.SIDES
                for s in cast("list[dict[str, Any]]", memory.get(side) or [])
            ],
            "peripherals": list(self.document.get("peripherals") or {}),
            "console": self.document.get("console"),
            "software": applications(self.target),
        }

    def record(self, found: list[Pending]) -> Ledger:
        """Grava as pendências ao lado da plataforma nova."""
        ledger = Ledger(
            {
                "project": str(self.origin.project),
                "board": self.origin.board,
            },
            tuple(item.as_json() for item in found),
        )
        write(self.platform, ledger)
        return ledger
