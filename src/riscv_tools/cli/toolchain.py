"""Lê da config o toolchain e os ajustes de construção."""

from pathlib import Path
from typing import Any, cast

from riscv_tools.compiler import BuildSetup, LinkSetup
from riscv_tools.config_schema import (
    Compilers,
    ToolchainConfig,
    isa_of,
    raw_section,
    toolchain_of,
    view,
)
from riscv_tools.config_views import (
    IncludeDir,
    SpikeMemory,
    SpikeTools,
)
from riscv_tools.libs_build import (
    BUILDER,
    DEFAULT_CACHE,
    generator_available,
    pthread_include,
)
from riscv_tools.spike_exec import SpikeTarget


def _rom_regions(mem: SpikeMemory) -> list[tuple[int, int]]:
    """Cobre o armazenamento de instruções e onde ele é ligado.

    Parameters
    ----------
    mem : SpikeMemory
        As chaves `memory` da configuração.

    Returns
    -------
    list of (int, int)
        Uma região quando os dois se tocam, senão o armazenamento que
        começa em `instr_origin` e depois a memória de instruções em
        `instr_base`.
    """
    origin = int(mem.instr_origin or 0)
    size = int(mem.instr_words) * 4
    base = int(origin if mem.instr_base is None else mem.instr_base)
    if base < origin or base > origin + size:
        return [(origin, size), (base, size)]
    return [(origin, base - origin + size)]


def _spike_mem_regions(cfg: dict[str, Any]) -> list[tuple[int, int]]:
    """Monta os mem_regions do generate_golden a partir da config.

    A configuração é a do projeto.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada do projeto. Usa
        memory.instr_words/data_base/data_words e, opcionalmente,
        memory.instr_origin e instr_base.

    Returns
    -------
    list of (int, int)
        As regiões da memória de instruções e depois a da memória de
        dados, em bytes. O Spike precisa da memória de instruções tanto
        a partir de `instr_origin`, onde um ELF bare-metal pode ser
        ligado, como em `instr_base`, onde o mapa a põe.
    """
    mem = view(cfg, "memory", SpikeMemory)
    return [*_rom_regions(mem), (mem.data_base, mem.data_words * 4)]


def spike_target(
    cfg: dict[str, Any], isa: str, entry_symbol: str = "_start"
) -> SpikeTarget:
    """Monta os ajustes de execução do Spike de um projeto.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada do projeto.
    isa : str
        O valor de `--isa=`, que deve bater com o march do teste.
    entry_symbol : str, optional
        O símbolo onde a execução começa. Padrão `_start`.

    Returns
    -------
    SpikeTarget
        Os binários, a ISA, as regiões de memória e os símbolos.
    """
    spike = view(cfg, "emulator", SpikeTools)
    tools = view(cfg, "toolchain", Compilers)
    return SpikeTarget(
        spike_bin=spike.spike_bin,
        nm_bin=tools.nm,
        isa=isa,
        mem_regions=_spike_mem_regions(cfg),
        tohost_symbol=spike.tohost_symbol,
        entry_symbol=entry_symbol,
        objcopy_bin=tools.objcopy,
    )


def _toolchain_cfg(cfg: dict[str, Any], root: Path) -> ToolchainConfig:
    """Retorna a seção `toolchain:` com o `specs` resolvido.

    O specs e o cache de bibliotecas são resolvidos contra a raiz do
    projeto. Sem `libs_cache`, o cache do `build-libs` é usado quando a
    máquina tem o gerador da imagem e as fontes dele.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada do projeto.
    root : Path
        O diretório raiz do projeto que consome.

    Returns
    -------
    ToolchainConfig
        A seção `toolchain` cujo `specs` (quando definido) é um caminho
        absoluto, para o gcc o achar de qualquer diretório.
    """
    toolchain = toolchain_of(cfg)
    if toolchain.specs:
        toolchain = toolchain.replace(
            specs=str((root / toolchain.specs).resolve())
        )
    cache = toolchain.libs_cache
    if cache is None:
        builder = str(toolchain.libs_build or BUILDER)
        found = generator_available(builder, toolchain.gcc)
        cache = str(DEFAULT_CACHE) if found else None
    toolchain = toolchain.replace(
        libs_cache=str((root / cache).resolve()) if cache else None
    )
    folders = [
        root / view(cfg, "paths", IncludeDir).include_dir,
        *include_dirs(cfg, root),
    ]
    found = pthread_include(toolchain, folders)
    return toolchain.replace(
        pthread_include=None if found is None else str(found)
    )


def optional_path(cfg: dict[str, Any], root: Path, key: str) -> Path | None:
    """Resolve um `paths.<key>` opcional contra a raiz do projeto.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada do projeto.
    root : Path
        O diretório raiz do projeto que consome.
    key : str
        A chave em `paths:` (por exemplo "crt0", "linker_script").

    Returns
    -------
    Path or None
        `root / paths.<key>`, ou None quando a chave não está definida.
    """
    value = raw_section(cfg, "paths").get(key)
    return root / value if value else None


def syscalls_sources(cfg: dict[str, Any], root: Path) -> list[Path]:
    """Resolve as fontes da plataforma compiladas com todo teste.

    São `paths.sources` (as partes próprias da plataforma no runtime,
    por exemplo `_exit`) e o opcional `paths.syscalls`, implementação
    autocontida (por exemplo de malloc()) para projetos que ligam com
    libc "none" (-nostdlib). Um projeto que não precisa de nenhuma as
    omite, e a função retorna uma lista vazia.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada do projeto.
    root : Path
        O diretório raiz do projeto que consome.

    Returns
    -------
    list of Path
        As entradas de `paths.sources` e depois `paths.syscalls`, se
        definido, cada uma sob a raiz do projeto, para entrar nos
        extra_sources de uma chamada do compile_test.
    """
    paths = raw_section(cfg, "paths")
    syscalls = paths.get("syscalls")
    return [
        *[root / source for source in paths.get("sources", [])],
        *([root / syscalls] if syscalls else []),
    ]


def include_dirs(cfg: dict[str, Any], root: Path) -> list[Path]:
    """Resolve `paths.include_dirs` contra a raiz do projeto.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada do projeto.
    root : Path
        O diretório raiz do projeto que consome.

    Returns
    -------
    list of Path
        As pastas sob a raiz do projeto, na ordem escrita (vazia quando
        a chave não existe).

    Raises
    ------
    ValueError
        `paths.include_dirs` não é uma lista de strings.
    """
    listed = cast(
        "object", raw_section(cfg, "paths").get("include_dirs") or []
    )
    if not isinstance(listed, list) or not all(
        isinstance(item, str) for item in cast("list[object]", listed)
    ):
        raise ValueError("paths.include_dirs must be a list of strings")
    return [root / item for item in cast("list[str]", listed)]


def build_setup(cfg: dict[str, Any], root: Path) -> BuildSetup:
    """Monta os ajustes de compilação de todo teste de um projeto.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada do projeto.
    root : Path
        O diretório raiz do projeto que consome.

    Returns
    -------
    BuildSetup
        O toolchain, a ISA, o diretório de include, o crt0, o linker
        script e as fontes de plataforma do projeto.
    """
    return BuildSetup(
        toolchain=_toolchain_cfg(cfg, root),
        isa=isa_of(cfg),
        default_timeout_seconds=cfg["quartus"]["default_timeout_seconds"],
        include_dir=root / view(cfg, "paths", IncludeDir).include_dir,
        include_dirs=include_dirs(cfg, root),
        link=LinkSetup(
            crt0=optional_path(cfg, root, "crt0"),
            linker=optional_path(cfg, root, "linker_script"),
            extra_sources=syscalls_sources(cfg, root),
        ),
    )
