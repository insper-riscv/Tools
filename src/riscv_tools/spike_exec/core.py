"""Prepara e lança execuções do Spike, comuns ao golden e ao spike-run.

O Spike e os binutils do GCC vêm da toolchain instalada na workstation.
Este módulo só monta a linha de comando, acrescenta a uma cópia do ELF
os símbolos que o Spike precisa e confere se o Spike instalado é
utilizável.
"""

import functools
import shutil
import subprocess
import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from riscv_tools.process import NO_LIMIT, allow_only, run_tool

# A saída padrão do `nm` tem exatamente 3 campos separados por espaço em
# cada linha de símbolo: endereço, tipo, nome.
_NM_LINE_FIELDS = 3
# Tamanho em bytes do registrador tohost do HTIF do Spike; o fromhost
# vem logo depois.
_HTIF_REGISTER_BYTES = 8
_SETUP_HINT = (
    "install Spike as described in insper-riscv/Infra's SPIKE_SETUP.md "
    "(it builds Spike with the debug module moved out of address 0)"
)


@dataclass(frozen=True)
class SpikeTarget:
    """Os ajustes de uma execução do Spike, comuns a todos os ELFs.

    Attributes
    ----------
    spike_bin : str
        Nome ou caminho do binário `spike` (veja require_spike).
    nm_bin : str
        Binário `nm` da toolchain do alvo, usado para resolver os
        símbolos de entrada e tohost.
    isa : str
        Valor de `--isa=`; deve corresponder ao march do próprio teste.
    mem_regions : list of (int, int)
        Pares (base, tamanho) em bytes, um por região de memória real.
    tohost_symbol : str
        Símbolo em que o programa escreve o veredito.
    entry_symbol : str
        Símbolo em que a execução começa.
    objcopy_bin : str
        Binário `objcopy` da toolchain do alvo, usado para acrescentar a
        uma cópia do ELF os símbolos que o Spike precisa.
    """

    spike_bin: str
    nm_bin: str
    isa: str
    mem_regions: list[tuple[int, int]]
    tohost_symbol: str
    entry_symbol: str = "_start"
    objcopy_bin: str = "riscv32-unknown-elf-objcopy"


def nm_listing(nm_bin: str, elf_path: Path, *flags: str) -> str:
    """Dá a lista de símbolos que o `nm` imprime para um ELF.

    Parameters
    ----------
    nm_bin : str
        O `nm` da toolchain.
    elf_path : Path
        O ELF a ler.
    *flags : str
        Opções do `nm`, como `-S`.

    Returns
    -------
    str
        O que o `nm` imprimiu.
    """
    done = run_tool(
        [nm_bin, *flags, str(elf_path)],
        check=True,
        capture_output=True,
        text=True,
        allowed=allow_only(nm_bin),
        timeout=NO_LIMIT,
    )
    return str(done.stdout)


def symbol_address(nm_bin: str, elf_path: Path, symbol: str) -> int:
    """Resolve o endereço de um símbolo pela tabela de um ELF.

    Parameters
    ----------
    nm_bin : str
        Nome ou caminho do binário `nm` da toolchain do alvo (por
        exemplo "riscv32-unknown-elf-nm").
    elf_path : Path
        Caminho do ELF a inspecionar.
    symbol : str
        Nome do símbolo a procurar.

    Returns
    -------
    int
        O endereço do símbolo.

    Raises
    ------
    RuntimeError
        symbol não está na tabela de símbolos de elf_path.
    """
    out = nm_listing(nm_bin, elf_path)
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == _NM_LINE_FIELDS and parts[2] == symbol:
            return int(parts[0], 16)
    raise RuntimeError(f"symbol {symbol!r} not found in {elf_path}")


@functools.cache
def require_spike(spike_bin: str) -> str:
    """Devolve o caminho de um Spike utilizável, ou levanta com ajuda.

    "Utilizável" quer dizer que o binário existe e põe o módulo de
    depuração longe do endereço 0: uma construção padrão aborta na
    partida com `devices at [0, 1000) and [0, 10000) overlap` para
    qualquer alvo cuja memória de instruções comece no endereço 0.

    Parameters
    ----------
    spike_bin : str
        O `emulator.spike_bin` do projeto (um nome no `PATH`, ou um
        caminho).

    Returns
    -------
    str
        Caminho resolvido do binário `spike`.

    Raises
    ------
    FileNotFoundError
        spike_bin não está no `PATH` e não é um arquivo existente.
    RuntimeError
        O binário ainda põe o módulo de depuração no endereço 0.
    """
    found = shutil.which(spike_bin)
    if found is None and Path(spike_bin).is_file():
        found = spike_bin
    if found is None:
        raise FileNotFoundError(f"{spike_bin!r} not found: {_SETUP_HINT}")

    probe = run_tool(
        [
            found,
            "--isa=rv32i",
            "-m0x0:0x10000",
            "--pc=0",
            "--disable-dtb",
            "/dev/null",
        ],
        check=False,
        capture_output=True,
        text=True,
        allowed=allow_only(found),
        timeout=NO_LIMIT,
    )
    if "overlap" in probe.stdout + probe.stderr:
        raise RuntimeError(
            f"{found} places its debug module at address 0: {_SETUP_HINT}"
        )
    return found


def spike_command(
    target: SpikeTarget,
    entry_pc: int,
    elf_path: Path,
    extra_args: tuple[str, ...] = (),
) -> list[str]:
    """Monta a linha de comando do Spike que roda elf_path no alvo.

    A memória padrão do Spike (0x80000000) e o vetor de reset da memória
    de boot (0x1000) colidem com um alvo cuja memória começa perto do
    endereço 0, então o comando passa todas as regiões reais e começa no
    ponto de entrada do ELF sem device tree.

    Parameters
    ----------
    target : SpikeTarget
        Os ajustes da execução; o `spike_bin` dele precisa ser o binário
        resolvido (veja require_spike) e o `isa` precisa listar as
        extensões na ordem canônica do Spike.
    entry_pc : int
        Endereço em bytes em que a execução começa.
    elf_path : Path
        ELF a rodar.
    extra_args : tuple of str, optional
        Argumentos postos antes do ELF (por exemplo `+signature=...`).

    Returns
    -------
    list of str
        A lista de argumentos para `subprocess.run`.
    """
    mem_flag = ",".join(
        f"{base:#x}:{size:#x}" for base, size in target.mem_regions
    )
    return [
        target.spike_bin,
        f"--isa={target.isa}",
        f"-m{mem_flag}",
        "--disable-dtb",
        f"--pc={entry_pc:#x}",
        *extra_args,
        str(elf_path),
    ]


def run_spike(
    cmd: list[str], timeout_s: float
) -> subprocess.CompletedProcess[str]:
    """Roda uma linha de comando do Spike e captura a saída em texto.

    Parameters
    ----------
    cmd : list of str
        A linha de comando (veja spike_command).
    timeout_s : float
        Segundos a esperar antes de desistir.

    Returns
    -------
    subprocess.CompletedProcess
        O processo terminado; um código de saída diferente de zero não é
        erro.

    Raises
    ------
    ToolTimeoutError
        O Spike ainda rodava depois de timeout_s.
    ToolRefusedError
        O comando quebra uma garantia de `Tool`, por exemplo o programa
        não foi encontrado.
    """
    return run_tool(
        cmd,
        check=False,
        capture_output=True,
        text=True,
        allowed=allow_only(cmd[0]),
        timeout=timeout_s,
    )


@contextmanager
def prepared_elf(
    objcopy_bin: str,
    nm_bin: str,
    elf_path: Path,
    tohost_symbol: str,
    extra_symbols: dict[str, int] | None = None,
) -> Generator[Path]:
    """Entrega cópia temporária de elf_path com os símbolos do Spike.

    O HTIF do Spike procura `tohost` e `fromhost` por esses nomes, e sem
    os dois ele nunca encerra ao terminar. A cópia ganha `tohost` como
    apelido quando o projeto usa outro nome, `fromhost` logo depois de
    `tohost` quando o script de ligação não o tem, e os símbolos extras
    pedidos (por exemplo `begin_signature`).

    Parameters
    ----------
    objcopy_bin : str
        Binário `objcopy` da toolchain do alvo.
    nm_bin : str
        Binário `nm` da toolchain do alvo.
    elf_path : Path
        ELF original, que não é alterado.
    tohost_symbol : str
        Nome do símbolo em que o programa escreve ao terminar.
    extra_symbols : dict of {str: int}, optional
        Símbolos absolutos adicionais a definir, do nome ao endereço.

    Yields
    ------
    Path
        Caminho do ELF temporário; removido quando o contexto termina.

    Raises
    ------
    RuntimeError
        tohost_symbol não está no ELF.
    subprocess.CalledProcessError
        O `objcopy` falhou.
    """
    tohost_addr = symbol_address(nm_bin, elf_path, tohost_symbol)
    symbols = dict(extra_symbols or {})
    if tohost_symbol != "tohost":
        symbols["tohost"] = tohost_addr
    try:
        symbol_address(nm_bin, elf_path, "fromhost")
    except RuntimeError:
        symbols["fromhost"] = tohost_addr + _HTIF_REGISTER_BYTES

    with tempfile.TemporaryDirectory(prefix="riscv-tools-spike-") as tmp:
        out = Path(tmp) / elf_path.name
        cmd = [objcopy_bin]
        for name, addr in symbols.items():
            cmd += ["--add-symbol", f"{name}={addr:#x},global"]
        run_tool(
            [*cmd, str(elf_path), str(out)],
            check=True,
            allowed=allow_only(cmd[0]),
            timeout=NO_LIMIT,
        )
        yield out
