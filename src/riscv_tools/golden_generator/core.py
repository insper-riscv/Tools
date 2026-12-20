"""Gera um golden de referência rodando o ELF de um teste no Spike.

Quando o programa escreve no tohost o valor HTIF de "pronto", o Spike
sai e grava num arquivo de assinatura a faixa de memória entre os
símbolos `begin_signature` e `end_signature`, uma palavra de 32 bits por
linha. Esses símbolos são acrescentados a uma cópia temporária do ELF,
então o linker script do projeto não precisa de nada a mais. O golden é
o que o programa deixou na faixa, tenha ele sinalizado passa ou falha.
"""

import json
import tempfile
from dataclasses import replace
from pathlib import Path

from riscv_tools.process import (
    ToolTimeoutError,
)
from riscv_tools.spike_exec import (
    SpikeTarget,
    nm_listing,
    prepared_elf,
    require_spike,
    run_spike,
    spike_command,
    symbol_address,
)

# `nm -S` imprime 4 campos separados por espaço em cada linha de símbolo
# com tamanho: endereço, tamanho, tipo, nome.
_NM_SIZED_LINE_FIELDS = 4
_WORD_BYTES = 4
_BYTE_MASK = 0xFF


def symbol_range(nm_bin: str, elf_path: Path, symbol: str) -> tuple[int, int]:
    """Obtém de um ELF a faixa de bytes [start, end) de um símbolo.

    Um teste declara uma variável global em C (por exemplo ``volatile
    unsigned int results[3];``) ou um rótulo em asm com uma diretiva
    ``.size`` explícita como sua região de resultados, em vez de passar
    --start e --end à mão. A faixa vem do ``nm -S``, que informa o
    tamanho de todo símbolo que tem um.

    Parameters
    ----------
    nm_bin : str
        Nome ou caminho do binário `nm` da toolchain alvo.
    elf_path : Path
        Caminho do ELF a inspecionar.
    symbol : str
        Nome do símbolo a procurar (por exemplo "results").

    Returns
    -------
    tuple of (int, int)
        Os endereços de byte (start, end); end é start + o tamanho do
        símbolo, exclusivo, no mesmo formato que addr_start/addr_end de
        generate_golden esperam.

    Raises
    ------
    RuntimeError
        symbol não está na tabela de símbolos de elf_path, ou tem
        tamanho registrado 0 (por exemplo, é um rótulo de código e não
        um objeto de dados com tamanho; o `nm -S` só informa tamanhos
        reais para estes últimos).
    """
    out = nm_listing(nm_bin, elf_path, "-S")
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == _NM_SIZED_LINE_FIELDS and parts[3] == symbol:
            start, size = int(parts[0], 16), int(parts[1], 16)
            if size == 0:
                raise RuntimeError(
                    f"symbol {symbol!r} in {elf_path} has size 0; nm -S only "
                    "reports real sizes for sized data objects (e.g. a C "
                    "global, or an asm label with an explicit `.size` "
                    "directive), not plain code/branch labels"
                )
            return start, start + size
    raise RuntimeError(f"symbol {symbol!r} not found in {elf_path}")


def generate_golden(
    target: SpikeTarget,
    elf_path: Path,
    addr_range: tuple[int, int],
    data_base: int = 0,
    timeout_s: float = 60.0,
) -> dict[int, int]:
    """Roda elf_path no Spike e captura uma faixa da memória de dados.

    A captura é feita no momento em que o programa sinaliza o término
    HTIF pelo tohost.

    Parameters
    ----------
    target : SpikeTarget
        As configurações da execução no Spike: binários, valor de
        `--isa=`, regiões de memória (toda região de memória real,
        passada como o `-m` do Spike) e os símbolos tohost e de entrada.
    elf_path : Path
        Caminho do ELF de teste compilado a rodar.
    addr_range : tuple of (int, int)
        Os endereços de byte (start, end) a capturar. `start` é
        inclusivo e `end` exclusivo; os dois são endereços ABSOLUTOS de
        ELF/Spike (por exemplo direto do `nm`), não relativos à memória
        de dados. A faixa é arredondada para cima em palavras inteiras
        de 32 bits, então um símbolo de 1 byte rende os 4 bytes da sua
        palavra.
    data_base : int, optional
        Endereço de byte base da RAM (memory.data_base). Ele é subtraído
        de todo endereço, então as chaves do golden são relativas à
        memória de dados. Padrão 0.
    timeout_s : float, optional
        Segundos de espera pelo sinal de término do programa.

    Returns
    -------
    dict of {int: int}
        Um dict {byte_address: byte_value} cobrindo todo endereço em
        [start, end), relativo à memória de dados (ver data_base), no
        mesmo formato que o golden JSON de mem_validator.compare espera
        (ver write_golden_json).

    Raises
    ------
    RuntimeError
        O Spike não gravou uma assinatura (o programa não sinalizou o
        término dentro de timeout_s, ou o Spike falhou), ou a assinatura
        tem um tamanho inesperado.
    """
    addr_start, addr_end = addr_range
    word_count = -(-(addr_end - addr_start) // _WORD_BYTES)
    signature_end = addr_start + word_count * _WORD_BYTES

    words = _signature_words(
        replace(target, spike_bin=require_spike(target.spike_bin)),
        elf_path,
        {"begin_signature": addr_start, "end_signature": signature_end},
        timeout_s,
    )
    if len(words) != word_count:
        raise RuntimeError(
            f"expected {word_count} signature word(s) for {elf_path}, "
            f"got {len(words)}"
        )

    out: dict[int, int] = {}
    for index, word in enumerate(words):
        base = addr_start + index * _WORD_BYTES - data_base
        for i in range(_WORD_BYTES):
            out[base + i] = (word >> (8 * i)) & _BYTE_MASK
    return out


def word_range(addr_range: tuple[int, int], size: int) -> tuple[int, int]:
    """Arredonda uma faixa de bytes a palavras inteiras de `size`.

    Parameters
    ----------
    addr_range : tuple of (int, int)
        Os endereços de byte (start, end), com `end` exclusivo.
    size : int
        O tamanho da palavra em bytes (4 ou 8).

    Returns
    -------
    tuple of (int, int)
        O mesmo start e um end que faz o comprimento ser múltiplo de
        `size`.

    Raises
    ------
    ValueError
        O start não é múltiplo de `size`.
    """
    start, end = addr_range
    if start % size:
        raise ValueError(f"start 0x{start:X} is not aligned to {size} bytes")
    return start, start + -(-(end - start) // size) * size


def group_words(golden: dict[int, int], size: int) -> dict[int, int]:
    """Junta os bytes de um golden em palavras little-endian.

    Parameters
    ----------
    golden : dict of {int: int}
        Um dict {byte_address: byte_value}, por exemplo de
        generate_golden.
    size : int
        O tamanho da palavra em bytes (4 para 32 bits, 8 para 64 bits).

    Returns
    -------
    dict of {int: int}
        Um dict {word_address: word_value}, em que o endereço é o do
        primeiro byte da palavra.

    Raises
    ------
    ValueError
        Uma palavra não tem no golden todos os seus `size` bytes.
    """
    words: dict[int, int] = {}
    for addr in sorted(golden):
        base = addr - addr % size
        if base in words:
            continue
        parts = [golden.get(base + i) for i in range(size)]
        if None in parts:
            raise ValueError(
                f"the word at 0x{base:X} does not have all of its "
                f"{size} bytes in the golden"
            )
        words[base] = sum(
            (part or 0) << (8 * i) for i, part in enumerate(parts)
        )
    return words


def _signature_words(
    spike: SpikeTarget,
    elf_path: Path,
    signature_symbols: dict[str, int],
    timeout_s: float,
) -> list[int]:
    """Roda elf_path no Spike e lê a assinatura que ele grava.

    Parameters
    ----------
    spike : SpikeTarget
        As configurações da execução, com `spike_bin` já resolvido.
    elf_path : Path
        O ELF de teste compilado.
    signature_symbols : dict of {str: int}
        Os endereços de `begin_signature` e `end_signature` a
        acrescentar aos símbolos do ELF.
    timeout_s : float
        Segundos de espera pelo sinal de término do programa.

    Returns
    -------
    list of int
        As palavras de 32 bits da assinatura.

    Raises
    ------
    RuntimeError
        O Spike estourou o tempo ou não gravou assinatura.
    """
    entry_pc = symbol_address(spike.nm_bin, elf_path, spike.entry_symbol)
    with (
        tempfile.TemporaryDirectory(prefix="riscv-tools-golden-") as tmp,
        prepared_elf(
            spike.objcopy_bin,
            spike.nm_bin,
            elf_path,
            spike.tohost_symbol,
            signature_symbols,
        ) as elf,
    ):
        signature = Path(tmp) / "signature.txt"
        cmd = spike_command(
            spike,
            entry_pc,
            elf,
            (
                f"+signature={signature}",
                f"+signature-granularity={_WORD_BYTES}",
            ),
        )
        try:
            proc = run_spike(cmd, timeout_s)
        except ToolTimeoutError as exc:
            raise RuntimeError(
                f"{elf_path} did not write {spike.tohost_symbol} "
                f"within {timeout_s}s"
            ) from exc
        if not signature.is_file():
            raise RuntimeError(
                f"spike wrote no signature for {elf_path} "
                f"(exit {proc.returncode}):\n{proc.stdout}{proc.stderr}"
            )
        return [int(line, 16) for line in signature.read_text().split()]


def write_golden_json(golden: dict[int, int], out_path: Path) -> None:
    """Grava um mapa de bytes num arquivo golden JSON.

    Usa o formato que mem_validator.compare espera.

    Parameters
    ----------
    golden : dict of {int: int}
        Um dict {address: value}: bytes de generate_golden, ou palavras
        de group_words.
    out_path : Path
        Caminho onde gravar o JSON (sobrescrito se já existir). As
        chaves são gravadas como strings hex de 8 dígitos, ordenadas e
        com zeros à esquerda ("0xNNNNNNNN").

    Returns
    -------
    None
    """
    payload = {
        f"0x{addr:08X}": value for addr, value in sorted(golden.items())
    }
    out_path.write_text(json.dumps(payload, indent=2) + "\n")
