"""Escreve o projeto de uma plataforma e os arquivos do mapa de memória.

É o caminho único da geração: o `board generate`, o `program` e o
orquestrador de testes na placa chamam `build`, que escreve (ou, com
`check`, só confere) o projeto do Quartus e chama o mesmo código do
`generate-memory-map` para o pacote do mapa, o linker e os cabeçalhos.
"""

import json
import os
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, ClassVar, cast

from riscv_tools import board_check, instruction_images, memory_map
from riscv_tools.board_generate.core import (
    Generated,
    GenerateRequest,
    check_project,
    generate,
    write_project,
)
from riscv_tools.board_inputs import InputError, resolve_board_name
from riscv_tools.board_schema import Catalog
from riscv_tools.board_schema.delegate import Delegate
from riscv_tools.board_schema.platform_fields import read_platform_file
from riscv_tools.catalog_location import boards_folder
from riscv_tools.memory_map.parts import parts
from riscv_tools.memory_map.storage import LOADED, lut_memories
from riscv_tools.migrate import pending
from riscv_tools.run_overrides import NO_OVERRIDES, RunOverrides
from riscv_tools.sources import ordered_sources

# Os nomes que as IPs de memória leem na pasta do projeto: a memória de
# instruções e a BOOT_MEMORY.
BOOT_IMAGE = "boot_memory_init.mif"
MEMORY_IMAGES = ("init.mif", BOOT_IMAGE)
# Os componentes do Memory com a memória em LUT ou MLAB e com a memória
# de instruções interna em lógica.
_LUT_COMPONENT = "Memory/lut_ram"
_LUT_FLASH_COMPONENT = "Memory/lut_flash"


@dataclass(frozen=True)
class ProjectCatalogs:
    """A placa e os catálogos de um pedido de projeto.

    Attributes
    ----------
    board : str or None
        A placa; `None` usa a da plataforma.
    boards_dir : str or None
        A pasta `boards/`; `None` é `Platform/boards`, quando ela
        existe, ou `boards`.
    chips_dir : str or None
        O catálogo de chips; `None` é `Memory/chips`.
    """

    board: str | None = None
    boards_dir: str | None = None
    chips_dir: str | None = None


@dataclass(frozen=True)
class ProjectOptions:
    """As opções de um pedido de projeto.

    Attributes
    ----------
    targets : tuple of str
        Componentes do `.qsf`; vazio usa o campo `top` da plataforma.
    seed : int
        Semente do `.qsf`.
    accept_inferred : bool
        Aceita construir com pino `inferred`.
    check : bool
        Só confere o disco, sem escrever.
    require_boot_image : bool
        Recusa a plataforma sem `boot_memory_init.mif` ao lado do
        `platform.yaml`. Quem grava a imagem depois (o `program`) ou só
        mede o projeto deixa desligado.
    """

    targets: tuple[str, ...] = ()
    seed: int = 5
    accept_inferred: bool = False
    check: bool = False
    require_boot_image: bool = False


@dataclass(frozen=True)
class ProjectRequest:
    """O pedido de um projeto.

    Os campos de `catalogs` e de `options` também são atributos de
    leitura do pedido (`request.seed` lê `request.options.seed`).

    Attributes
    ----------
    root : Path
        A raiz do espaço de trabalho.
    platform : str
        O `platform.yaml`, relativo à raiz.
    out : str
        A pasta de saída, relativa à raiz.
    catalogs : ProjectCatalogs
        A placa, a pasta das placas e o catálogo de chips.
    options : ProjectOptions
        Os componentes do `.qsf`, a semente, os pinos inferidos e o
        modo de só conferir.
    overrides : RunOverrides
        As opções globais da linha de comando.
    """

    root: Path
    platform: str
    out: str
    catalogs: ProjectCatalogs = field(default_factory=ProjectCatalogs)
    options: ProjectOptions = field(default_factory=ProjectOptions)
    overrides: RunOverrides = NO_OVERRIDES

    board: ClassVar[Delegate[str | None]] = Delegate("catalogs")
    boards_dir: ClassVar[Delegate[str | None]] = Delegate("catalogs")
    chips_dir: ClassVar[Delegate[str | None]] = Delegate("catalogs")
    targets: ClassVar[Delegate[tuple[str, ...]]] = Delegate("options")
    seed: ClassVar[Delegate[int]] = Delegate("options")
    accept_inferred: ClassVar[Delegate[bool]] = Delegate("options")
    check: ClassVar[Delegate[bool]] = Delegate("options")
    require_boot_image: ClassVar[Delegate[bool]] = Delegate("options")


@dataclass(frozen=True)
class ProjectResult:
    """O que `build` fez.

    Attributes
    ----------
    generated : Generated
        O projeto gerado.
    folder : Path
        A pasta do projeto.
    problems : list of str
        Arquivos ausentes ou desatualizados, só com `check`.
    map_files : list of Path
        Arquivos do mapa escritos, só sem `check`.
    """

    generated: Generated
    folder: Path
    problems: list[str] = field(default_factory=list[str])
    map_files: list[Path] = field(default_factory=list[Path])


def _boards_dir(request: ProjectRequest) -> Path:
    """Escolhe a pasta do catálogo de placas de um pedido.

    Parameters
    ----------
    request : ProjectRequest
        O pedido.

    Returns
    -------
    Path
        A pasta pedida em `boards_dir` ou o catálogo do espaço de
        trabalho.
    """
    if request.boards_dir:
        return request.root / request.boards_dir
    return boards_folder(request.root)


def _chips_dir(request: ProjectRequest) -> Path:
    """Escolhe a pasta do catálogo de chips de um pedido.

    Parameters
    ----------
    request : ProjectRequest
        O pedido.

    Returns
    -------
    Path
        A pasta pedida em `chips_dir` ou o catálogo do espaço de
        trabalho.
    """
    if request.chips_dir:
        return request.root / request.chips_dir
    return Catalog.for_root(request.root).chips


def sources_of(
    root: Path, targets: list[str], project: Path
) -> tuple[str, ...]:
    """Resolve o fecho de fontes dos alvos para caminhos do projeto.

    Parameters
    ----------
    root : Path
        A raiz do espaço de trabalho.
    targets : list of str
        Os componentes.
    project : Path
        A pasta do projeto gerado.

    Returns
    -------
    tuple of str
        Os caminhos relativos à pasta do projeto.
    """
    if not targets:
        return ()
    return tuple(
        Path(os.path.relpath(root / path, project)).as_posix()
        for path in ordered_sources(root, targets)
    )


def repository_root(platform: Path, fallback: Path) -> Path:
    """Acha o clone do repositório que contém a plataforma.

    Num projeto consumidor (Tests, Certification) o repositório da
    plataforma é um submódulo, e os repositórios que os componentes
    pedem (Common-Components, Memory e os outros) são submódulos dele, e
    não da raiz do consumidor. A lista de fontes parte, por isso, da
    pasta que tem o `paths.yaml` da plataforma.

    Parameters
    ----------
    platform : Path
        O `platform.yaml`.
    fallback : Path
        A raiz do espaço de trabalho, quando nenhuma pasta acima da
        plataforma tem `paths.yaml`.

    Returns
    -------
    Path
        A pasta mais próxima acima da plataforma com `paths.yaml`.
    """
    for folder in platform.parents:
        if (folder / "paths.yaml").is_file():
            return folder
    return fallback


def targets_of(
    platform: Path,
    given: tuple[str, ...],
    overrides: RunOverrides = NO_OVERRIDES,
) -> list[str]:
    """Escolhe os componentes cujo fecho de fontes entra no `.qsf`.

    Parameters
    ----------
    platform : Path
        O `platform.yaml`, cujo campo `top` vale sem alvos dados.
    given : tuple of str
        Os alvos pedidos.
    overrides : RunOverrides, optional
        As opções globais da linha de comando (`--profile`, `--memory`).

    Returns
    -------
    list of str
        Os alvos dados ou, sem eles, o `top` da plataforma; com uma
        memória `storage: lut`, também a memória em lógica.
    """
    loaded = memory_map.load_platform(platform, overrides)
    top: Any = list(given) or loaded.get("top") or []
    listed: list[Any] = (
        [top] if isinstance(top, str) else cast("list[Any]", top)
    )
    found = [str(item) for item in listed]
    # O `top` da plataforma não cita a memória em lógica, que só entra
    # no projeto quando um segmento a pede.
    in_logic = lut_memories(loaded)
    if found and in_logic:
        found.append(_LUT_COMPONENT)
        if any(item.use == LOADED for item in in_logic):
            found.append(_LUT_FLASH_COMPONENT)
    return found


def _memory_map(
    root: Path,
    platform: Path,
    check: bool,
    overrides: RunOverrides = NO_OVERRIDES,
) -> tuple[list[str], list[Path]]:
    """Escreve ou confere os arquivos do mapa de memória da plataforma.

    Parameters
    ----------
    root : Path
        A raiz do espaço de trabalho.
    platform : Path
        O `platform.yaml`.
    check : bool
        Verdadeiro compara com o disco em vez de escrever.
    overrides : RunOverrides, optional
        As opções globais da linha de comando (`--profile`, `--memory`).

    Returns
    -------
    tuple of (list of str, list of Path)
        Os problemas da conferência e os arquivos escritos; ambos vazios
        sem a seção `generate`.
    """
    if "generate" not in memory_map.load_platform(platform, overrides):
        return [], []
    if check:
        _, problems = memory_map.check_all(platform, root, overrides)
        return [str(problem) for problem in problems], []
    return [], memory_map.write_all(platform, root, overrides)


def _with_capacity(
    result: Generated, platform: Path, request: ProjectRequest
) -> Generated:
    """Junta ao projeto o relatório de cabimento.

    O cabimento é uma regra do validador (V11 a V13): passar de 100 % de
    um recurso recusa a geração, e o resto vira aviso. O módulo do
    validador é importado aqui porque ele importa, pelo leitor de
    configuração, o pacote que contém este módulo.

    Parameters
    ----------
    result : Generated
        O projeto gerado.
    platform : Path
        O `platform.yaml`.
    request : ProjectRequest
        O pedido, que dá a placa e as pastas do catálogo.

    Returns
    -------
    Generated
        O projeto com `capacity.json` e os avisos do cabimento, ou ele
        mesmo quando a família não tem calibração.

    Raises
    ------
    InputError
        Se o perfil passa da capacidade da placa.
    """
    data = read_platform_file(platform)
    catalog = Catalog(
        _boards_dir(request),
        _chips_dir(request),
    )
    report, findings = board_check.fit_report(
        data, resolve_board_name(data, request.board), catalog
    )
    errors = [str(item) for item in findings if item.level == "E"]
    if errors:
        raise InputError("; ".join(errors))
    if report is None:
        return result
    text = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    return replace(
        result,
        files={**result.files, "capacity.json": text},
        warnings=[*result.warnings, *(str(item) for item in findings)],
    )


def _with_images(
    result: Generated, platform: Path, overrides: RunOverrides = NO_OVERRIDES
) -> Generated:
    """Junta ao projeto as imagens de memória da plataforma.

    As IPs de memória de instruções e de BOOT_MEMORY leem `./init.mif` e
    `./boot_memory_init.mif` da pasta do projeto. Sem as cópias, o
    Quartus avisa (127003) e a memória sai zerada no bitstream.

    Parameters
    ----------
    result : Generated
        O projeto gerado.
    platform : Path
        O `platform.yaml`; as imagens ficam na pasta dele.
    overrides : RunOverrides, optional
        As opções globais da linha de comando (`--profile`, `--memory`).

    Returns
    -------
    Generated
        O projeto com uma cópia de cada imagem que existe ao lado do
        `platform.yaml`, ou ele mesmo quando a plataforma não tem
        nenhuma. Com várias memórias de instrução, o `init.mif` é
        repartido num arquivo por memória emulada, todos escritos (em
        zeros sem a imagem).
    """
    images = {
        name: (platform.parent / name).read_text(encoding="utf-8")
        for name in MEMORY_IMAGES
        if (platform.parent / name).is_file()
    }
    several = parts(memory_map.load_platform(platform, overrides))
    if several:
        source = platform.parent / instruction_images.FIRST_IMAGE
        words = instruction_images.words_of(source) if source.is_file() else []
        origin = several[0].storage_origin
        images |= instruction_images.split(several, words, origin)
    if not images:
        return result
    return replace(result, files={**result.files, **images})


def _check_migration(platform: Path) -> None:
    """Recusa o hardware de um projeto migrado com pendências.

    Parameters
    ----------
    platform : Path
        O `platform.yaml`.

    Raises
    ------
    InputError
        Enquanto uma pendência da migração impede a geração.
    """
    try:
        ledger = pending.read(platform)
    except ValueError as bad:
        raise InputError(str(bad)) from bad
    if ledger is None or not ledger.blocking:
        return
    listed = ", ".join(str(item["id"]) for item in ledger.blocking)
    raise InputError(
        f"the migration of this project has pending items ({listed}); "
        "resolve them with `riscv-tools platform apply`"
    )


def _check_boot_image(platform: Path) -> None:
    """Recusa a plataforma cuja BOOT_MEMORY ficaria sem conteúdo.

    A IP da BOOT_MEMORY lê `./boot_memory_init.mif` do projeto. Sem o
    arquivo ao lado do `platform.yaml` o Quartus só avisa (127003) e o
    bitstream sai com a memória zerada, e a placa não passa do boot.

    Parameters
    ----------
    platform : Path
        O `platform.yaml`.

    Raises
    ------
    InputError
        Quando `boot_memory_init.mif` não existe ao lado dele.
    """
    if (platform.parent / BOOT_IMAGE).is_file():
        return
    raise InputError(
        f"{BOOT_IMAGE} is missing next to {platform.name}: the "
        "BOOT_MEMORY would go into the bitstream empty and the board "
        "would not boot; build the image (see gen_boot_memory_mifs.py) "
        "or pass --no-boot-image for a project that is only measured "
        "or that gets the image later"
    )


def build(request: ProjectRequest) -> ProjectResult:
    """Gera o projeto e o mapa de memória de uma plataforma.

    Parameters
    ----------
    request : ProjectRequest
        O pedido.

    Returns
    -------
    ProjectResult
        O projeto, a pasta, os problemas da conferência e os arquivos
        do mapa.

    Raises
    ------
    InputError, PinError, PllError, SdcError, SourcesError
        Se uma entrada é inválida, ou se o pedido exige a imagem da
        BOOT_MEMORY e ela não existe.
    """
    root = request.root
    platform = root / request.platform
    _check_migration(platform)
    if request.require_boot_image:
        _check_boot_image(platform)
    out = root / request.out
    base = GenerateRequest(
        platform,
        request.board,
        _boards_dir(request),
        _chips_dir(request),
        accept_inferred=request.accept_inferred,
        seed=request.seed,
    )
    probe = generate(base, request.overrides)
    project = out / probe.folder
    targets = targets_of(platform, request.targets, request.overrides)
    repository = repository_root(platform, root)
    result = _with_images(
        _with_capacity(
            generate(
                GenerateRequest(
                    platform,
                    request.board,
                    base.boards_dir,
                    base.chips_dir,
                    sources_of(repository, targets, project),
                    request.accept_inferred,
                    request.seed,
                ),
                request.overrides,
            ),
            platform,
            request,
        ),
        platform,
        request.overrides,
    )
    if request.check:
        problems = check_project(out, result)
        map_problems, _ = _memory_map(
            repository, platform, True, request.overrides
        )
        return ProjectResult(result, project, problems + map_problems)
    folder = write_project(out, result)
    _, written = _memory_map(repository, platform, False, request.overrides)
    return ProjectResult(result, folder, [], written)


def request_from_config(
    root: Path,
    generate_cfg: dict[str, Any],
    board: str | None = None,
    seed: int = 5,
    overrides: RunOverrides = NO_OVERRIDES,
) -> ProjectRequest:
    """Monta o pedido da chave `quartus.generate` da configuração.

    Parameters
    ----------
    root : Path
        A raiz do espaço de trabalho.
    generate_cfg : dict of {str: Any}
        `platform` e `out`, e opcionalmente `boards_dir`, `chips_dir` e
        `accept_inferred_pins`.
    board : str or None
        A placa pedida na linha de comando.
    seed : int
        Semente do `.qsf`.
    overrides : RunOverrides, optional
        As opções globais da linha de comando.

    Returns
    -------
    ProjectRequest
        O pedido, que escreve o projeto.
    """
    return ProjectRequest(
        root=root,
        platform=str(generate_cfg["platform"]),
        out=str(generate_cfg.get("out", "build")),
        catalogs=ProjectCatalogs(
            board=board,
            boards_dir=generate_cfg.get("boards_dir"),
            chips_dir=generate_cfg.get("chips_dir"),
        ),
        options=ProjectOptions(
            seed=seed,
            accept_inferred=bool(generate_cfg.get("accept_inferred_pins")),
        ),
        overrides=overrides,
    )
