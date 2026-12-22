"""Monta a memória de boot de uma plataforma e a mede.

O linker script gerado já tem um `ASSERT` que recusa uma memória de boot
maior que a BOOT_MEMORY, mas só quando alguém faz o link. A medida daqui
roda antes do hardware. Ela monta e liga o `boot_memory.S` da plataforma
com o toolchain, com as checagens de tamanho do linker script
desligadas, para que uma memória de boot grande demais seja medida em
vez de recusada, e diz quantos bytes cada arquivo fonte (a base e um
fragmento por extensão) colocou na imagem.

O `boot_memory.S` fica ao lado do linker script gerado
(`generate.boot_ld` da plataforma), e a ISA base do core (`rv32i`,
`rv32e`, `rv64i` ou `rv64e`) é o `-march` da compilação.
"""

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, cast

from riscv_tools.boot_memory import boot_gcc_args
from riscv_tools.core_map.march import abi_of, platform_core
from riscv_tools.memory_map import core as map_core
from riscv_tools.memory_map.expressions import evaluate
from riscv_tools.process import NO_LIMIT, allow_only, run_tool
from riscv_tools.run_overrides import NO_OVERRIDES, RunOverrides

# Bytes de uma instrução da BOOT, que é só da base (sem a extensão C).
INSTRUCTION_BYTES = 4
BOOT_SOURCE = "boot_memory.S"
# O começo de um ASSERT do linker script e o que conta nos parênteses
# dele: os de dentro de uma string não contam.
_ASSERT = re.compile(r"ASSERT\s*\(")
_PARENTHESES = re.compile(r'"[^"]*"|[()]')
_LENGTH = re.compile(r"LENGTH\s*=\s*0x[0-9A-Fa-f]+")
# Maior comprimento que o linker script de medida dá à memória.
_WIDE = "LENGTH = 0x10000000"
_SECTION = re.compile(r"^\s*\d+\s+(\S+)\s+([0-9a-f]+)\s+([0-9a-f]+)\s")
_LINE = re.compile(r"^(\S.*?):(\d+)(?: \(discriminator \d+\))?$")
_INSN = re.compile(r"^\s+[0-9a-f]+:\s")


@dataclass(frozen=True)
class BootTools:
    """Os programas da toolchain que medem a memória de boot.

    Parameters
    ----------
    gcc : str
        O compilador.
    objdump : str
        O `objdump`.
    """

    gcc: str = "riscv32-unknown-elf-gcc"
    objdump: str = "riscv32-unknown-elf-objdump"


@dataclass(frozen=True)
class BootSize:
    """O que a memória de boot montada ocupa.

    Parameters
    ----------
    platform : str
        O arquivo de plataforma, a partir da raiz do projeto, para as
        mensagens.
    used : int
        Os bytes da base da BOOT_MEMORY até o fim da última seção,
        incluído o espaço reservado do ponto de espera.
    limit : int
        O tamanho da BOOT_MEMORY em bytes.
    base : str
        `rv32i`, `rv32e`, `rv64i` ou `rv64e`, o `-march` da compilação.
    by_file : dict of {str: int}
        Os bytes de instruções que cada arquivo fonte colocou na imagem,
        os maiores primeiro.
    """

    platform: str
    used: int
    limit: int
    base: str
    by_file: dict[str, int] = field(default_factory=dict[str, int])

    @property
    def fits(self) -> bool:
        """Diz se a memória de boot cabe na BOOT_MEMORY."""
        return self.used <= self.limit


def _without_end_asserts(text: str) -> str:
    """Remove cada `ASSERT` que compara com `LENGTH` de uma memória."""
    kept: list[str] = []
    done = 0
    for found in _ASSERT.finditer(text):
        end = _closing(text, found.end())
        if found.start() < done or "LENGTH(" not in text[found.start() : end]:
            continue
        kept.append(text[done : found.start()])
        done = len(text) - len(text[end:].lstrip())
    return "".join([*kept, text[done:]])


def _closing(text: str, start: int) -> int:
    """Acha onde fecha o parêntese aberto logo antes de `start`."""
    depth = 1
    for found in _PARENTHESES.finditer(text, start):
        depth += {"(": 1, ")": -1}.get(found.group(0), 0)
        if not depth:
            return found.end()
    raise ValueError("unbalanced parentheses in an ASSERT of the script")


def measure_script(text: str) -> str:
    """Transforma um linker script gerado num que nunca recusa.

    Parameters
    ----------
    text : str
        O `boot_memory.ld` gerado.

    Returns
    -------
    str
        O script sem o `ASSERT` que compara o fim da imagem com a
        memória, e com uma memória grande o bastante para qualquer
        memória de boot. O `ASSERT` da seção de reset permanece.
    """
    out = _without_end_asserts(text)
    return _LENGTH.sub(_WIDE, out)


def _run(command: list[str]) -> str:
    """Roda uma ferramenta e devolve o que ela imprime.

    Parameters
    ----------
    command : list of str
        O programa e seus argumentos.

    Returns
    -------
    str
        A saída padrão.

    Raises
    ------
    ValueError
        Se a ferramenta falhar. A mensagem traz a saída de erro dela.
    """
    try:
        done = run_tool(
            command,
            check=False,
            capture_output=True,
            text=True,
            allowed=allow_only(command[0]),
            timeout=NO_LIMIT,
        )
    except FileNotFoundError as error:
        raise ValueError(f"{command[0]} is not on the PATH") from error
    if done.returncode:
        raise ValueError(
            f"{PurePosixPath(command[0]).name} failed on the boot memory:\n"
            f"{done.stderr.strip()}"
        )
    return done.stdout


def image_end(objdump: str, elf: Path) -> int:
    """Acha o endereço onde termina a última seção da imagem.

    Parameters
    ----------
    objdump : str
        O `objdump` do toolchain.
    elf : Path
        A memória de boot já ligada.

    Returns
    -------
    int
        O maior `endereço + tamanho` das seções que têm código.

    Raises
    ------
    ValueError
        Se a ferramenta falhar ou o ELF não tiver seção `.text*`.
    """
    end = 0
    for line in _run([objdump, "-h", str(elf)]).splitlines():
        found = _SECTION.match(line)
        if found and found.group(1).startswith(".text"):
            size, address = int(found.group(2), 16), int(found.group(3), 16)
            end = max(end, address + size)
    if not end:
        raise ValueError(
            f"{elf.name} has no .text* section to measure; check the "
            "boot linker script"
        )
    return end


def _bytes_by_file(objdump: str, elf: Path, root: Path) -> dict[str, int]:
    """Conta os bytes de instruções que cada arquivo fonte colocou.

    Parameters
    ----------
    objdump : str
        O `objdump` do toolchain.
    elf : Path
        A memória de boot ligada com `-g`.
    root : Path
        A raiz do projeto, a que os nomes ficam relativos.

    Returns
    -------
    dict of {str: int}
        Os bytes de instruções de cada arquivo, os maiores primeiro.
    """
    count: Counter[str] = Counter()
    current = ""
    listing = _run([objdump, "-d", "-l", "--no-show-raw-insn", str(elf)])
    for line in listing.splitlines():
        marker = _LINE.match(line)
        if marker:
            current = _relative(marker.group(1), root)
        elif current and _INSN.match(line):
            count[current] += INSTRUCTION_BYTES
    return dict(count.most_common())


def _relative(name: str, root: Path) -> str:
    """Escreve um caminho de fonte relativo à raiz do projeto.

    Parameters
    ----------
    name : str
        O caminho como está na informação de depuração.
    root : Path
        A raiz do projeto.

    Returns
    -------
    str
        O caminho a partir da raiz quando o arquivo está sob ela, com os
        `..` dos includes resolvidos. Caso contrário, o nome como está.
    """
    path = Path(name).resolve()
    if path.is_relative_to(root.resolve()):
        return path.relative_to(root.resolve()).as_posix()
    return name


def _platform_paths(
    platform: dict[str, Any], platform_path: Path, root: Path
) -> tuple[Path, Path, int, int]:
    """Acha os arquivos e a BOOT_MEMORY de uma plataforma.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.
    platform_path : Path
        O arquivo de plataforma.
    root : Path
        A raiz do projeto.

    Returns
    -------
    tuple of (Path, Path, int, int)
        O linker script gerado, o `boot_memory.S` ao lado dele e a base
        e o tamanho da BOOT_MEMORY.

    Raises
    ------
    ValueError
        Se a plataforma não gerar um linker script de boot ou o
        `boot_memory.S` dele não existir.
    """
    spec = map_core.platform_dict(platform, "generate").get("boot_ld")
    if not isinstance(spec, dict) or "path" not in spec:
        raise ValueError(
            f"{platform_path.name} has no generate.boot_ld, so there is "
            "no boot memory to measure"
        )
    script = root / str(cast(dict[str, Any], spec)["path"])
    source = script.parent / BOOT_SOURCE
    if not source.is_file():
        raise ValueError(f"{BOOT_SOURCE} is not beside {script}")
    first = map_core.platform_list(platform, "regions")[0]
    return script, source, evaluate(first["base"]), evaluate(first["size"])


def measure_boot_size(
    platform_path: Path,
    root: Path,
    build_dir: Path,
    tools: BootTools | None = None,
    overrides: RunOverrides = NO_OVERRIDES,
) -> BootSize:
    """Monta a memória de boot de uma plataforma e a mede.

    Parameters
    ----------
    platform_path : Path
        O YAML da plataforma.
    root : Path
        A raiz do projeto, de onde partem os caminhos da plataforma.
    build_dir : Path
        Onde a compilação de medida é escrita (criado se não existir).
    tools : BootTools, optional
        O compilador e o `objdump` do toolchain.
    overrides : RunOverrides, optional
        As opções globais da linha de comando (`--profile`, `--memory`).

    Returns
    -------
    BootSize
        Os bytes que a memória de boot ocupa, o tamanho da BOOT_MEMORY e
        os bytes de cada arquivo fonte.

    Raises
    ------
    ValueError
        Se a plataforma não tiver o que medir ou o toolchain falhar.
    """
    tools = tools or BootTools()
    platform = map_core.load_platform(platform_path, overrides)
    script, source, origin, limit = _platform_paths(
        platform, platform_path, root
    )
    core = platform_core(platform)
    base = f"rv{core['xlen']}{str(core['base']).lower()}"
    build_dir.mkdir(parents=True, exist_ok=True)
    wide = build_dir / "boot_memory_measure.ld"
    wide.write_text(measure_script(script.read_text()))
    elf = build_dir / "boot_memory_measure.elf"
    _run(
        [
            tools.gcc,
            *boot_gcc_args(base, abi_of(core), wide, source, elf, "-g"),
        ]
    )
    return BootSize(
        platform=_relative(str(platform_path), root),
        used=image_end(tools.objdump, elf) - origin,
        limit=limit,
        base=base,
        by_file=_bytes_by_file(tools.objdump, elf, root),
    )


def boot_size_message(size: BootSize) -> str:
    """Escreve o resultado de uma medida para o terminal.

    Parameters
    ----------
    size : BootSize
        A medida.

    Returns
    -------
    str
        Uma linha inicial (o tamanho, ou V-B3 com o excesso e o que
        fazer) e depois os bytes de cada arquivo fonte, os maiores
        primeiro.
    """
    if size.fits:
        head = (
            f"boot size OK: {size.used} of {size.limit} bytes "
            f"({size.base}) in {size.platform}"
        )
    else:
        head = (
            f"V-B3 the boot memory of {size.platform} assembles to "
            f"{size.used} bytes ({size.base}) and the BOOT_MEMORY has "
            f"{size.limit}, {size.used - size.limit} bytes over; drop an "
            "extension that the board does not use or grow "
            "memory.boot.size"
        )
    files = [
        f"  {taken:5d} bytes  {name}" for name, taken in size.by_file.items()
    ]
    return "\n".join([head, *files])
