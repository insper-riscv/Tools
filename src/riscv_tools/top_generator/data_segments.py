"""Compõe várias memórias de dados atrás dos decodificadores de faixas.

Um `mem_range_decoder` do Memory fica na porta de dados de RAM do SoC e
outro, só com `fetch`, na de instruções. Cada memória recebe o endereço
menos o início da própria faixa. A SDRAM, que tem uma ponte por porta no
seu árbitro, liga-se direto aos dois, e a SRAM e a RAM emulada, de uma
porta, passam pelo `ram_port_arbiter`. As faces do SoC são `rd_` e
`ri_`, os barramentos dos decodificadores `rsd_` e `rsi_`, as da SDRAM
`sdd_` e `sdi_`, e o chip de uma porta da memória na posição `n` é
`cm<n>_`.

Todo chip de RAM só troca o dado lido na borda do avanço, então os
decodificadores têm `late_rdata` em todas as faixas e `late_outside`.
"""

import re

from riscv_tools.board_inputs import InputError
from riscv_tools.memory_map import memory
from riscv_tools.memory_map.expressions import evaluate
from riscv_tools.memory_map.parts import Part, data_parts
from riscv_tools.top_generator import backends
from riscv_tools.top_generator.segments import Block
from riscv_tools.top_generator.spec import TopSpec
from riscv_tools.top_generator.sram import sram_backend

# A face de instruções do árbitro quando a busca não alcança a RAM.
_NO_FETCH = (
    "i_b_addr => (others => '0'), i_b_rden => '0', i_b_line => '0', "
    "i_b_advance => '0',\n\t\t\to_b_ready => open, o_b_rdata => open, "
    "o_b_rdata_x => open"
)


def fetches(spec: TopSpec) -> bool:
    """Diz se a busca de instrução alcança a RAM.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    bool
        O `fetch` do lado de dados.
    """
    entry = spec.platform["memory"]["ram"]
    return bool(entry.get("fetch"))


def _slice(index: int, width: int) -> tuple[int, int]:
    """Dá os bits de um escravo num barramento concatenado."""
    return width * index + width - 1, width * index


def _minus(signal: str, delta: int) -> str:
    """Escreve o endereço menos uma constante de 32 bits.

    A constante é escrita em hexadecimal porque uma base alta não cabe
    num `natural` do VHDL.
    """
    if not delta:
        return signal
    sign = "-" if delta > 0 else "+"
    return (
        f"std_logic_vector(unsigned({signal}) {sign} "
        f'unsigned\'(x"{abs(delta):08X}"))'
    )


def _offset(part: Part) -> int:
    """Dá o byte do chip onde o segmento começa, 0 sem `offset`."""
    return 0 if part.offset is None else evaluate(part.offset)


def _sdram_glue(spec: TopSpec, part: Part) -> Block:
    """Liga as pontes da SDRAM aos decodificadores."""
    # O byte do chip é o `offset` mais a posição dentro da faixa.
    delta = part.base - _offset(part)
    i = part.index
    high, low = _slice(i, 32)
    x_high, x_low = _slice(i, 96)
    body = (
        f"\t-- Memória de dados {i}, SDRAM: as pontes recebem o endereço já "
        "no chip.\n"
        f"\tsdd_addr <= {_minus('rsd_addr', delta)};\n"
        "\tsdd_wdata <= rsd_wdata;\n"
        "\tsdd_be <= rsd_be;\n"
        f"\tsdd_rden <= rsd_rden({i});\n"
        f"\tsdd_wren <= rsd_wren({i});\n"
        "\tsdd_line <= rsd_line;\n"
        "\tsdd_wdx <= rsd_wdx;\n"
        f"\tsdd_adv <= rsd_adv({i});\n"
        f"\trsd_ready({i}) <= sdd_ready;\n"
        f"\trsd_rdata({high} downto {low}) <= sdd_rdata;\n"
        f"\trsd_rdx({x_high} downto {x_low}) <= sdd_rdx;\n"
    )
    if fetches(spec):
        body += (
            f"\tsdi_addr <= {_minus('rsi_addr', delta)};\n"
            f"\tsdi_rden <= rsi_rden({i});\n"
            "\tsdi_line <= rsi_line;\n"
            f"\tsdi_adv <= rsi_adv({i});\n"
            f"\trsi_ready({i}) <= sdi_ready;\n"
            f"\trsi_rdata({high} downto {low}) <= sdi_rdata;\n"
            f"\trsi_rdx({x_high} downto {x_low}) <= sdi_rdx;\n"
        )
    return Block([], body)


def _arbiter(spec: TopSpec, part: Part) -> Block:
    """Escreve o árbitro de um chip de uma porta e os endereços dele."""
    i = part.index
    high, low = _slice(i, 32)
    x_high, x_low = _slice(i, 96)
    fetch = _NO_FETCH
    lines = f"\tdm{i}_addr <= {_minus('rsd_addr', part.base)};\n"
    if fetches(spec):
        lines += f"\tim{i}_addr <= {_minus('rsi_addr', part.base)};\n"
        fetch = (
            f"i_b_addr => im{i}_addr, i_b_rden => rsi_rden({i}), "
            f"i_b_line => rsi_line, i_b_advance => rsi_adv({i}),\n"
            f"\t\t\to_b_ready => rsi_ready({i}), "
            f"o_b_rdata => rsi_rdata({high} downto {low}), "
            f"o_b_rdata_x => rsi_rdx({x_high} downto {x_low})"
        )
    body = backends.template("data_arbiter_body").format(
        index=i,
        data_high=high,
        data_low=low,
        line_high=x_high,
        line_low=x_low,
        fetch=fetch,
    )
    signals = backends.template("data_arbiter_signals").format(index=i)
    return Block(signals.rstrip().split("\n"), f"{lines}\n{body}")


def _emulated(part: Part) -> Block:
    """Escreve o chip de uma memória emulada sobre um bloco."""
    words = part.storage_bytes // 4
    bits = (words - 1).bit_length()
    fields = {
        "index": part.index,
        "storage": part.storage_bytes,
        "words": words,
        "bits": bits,
        "word_high": bits - 1,
        "latency": part.latency.get("first", 0),
    }
    signals = backends.template("data_chip_signals").format(**fields)
    return Block(
        signals.rstrip().split("\n"),
        backends.template("data_emulated_body").format(**fields),
    )


def _sram(spec: TopSpec, part: Part, notes: list[str]) -> Block:
    """Escreve o controlador da SRAM atrás do árbitro.

    O bloco é o da SRAM única, com a face do chip renomeada e sem a face
    de instruções do SoC.
    """
    signals, body = sram_backend(spec, notes, shared=True)
    if not body:
        raise InputError(f"E data memory {part.index}: {notes[-1]}")
    face = f"cm{part.index}_"
    kept = [
        re.sub(r"\brd_", face, line)
        for line in signals
        if "signal ri_" not in line
    ]
    return Block(kept, re.sub(r"\brd_", face, body))


def _one_port(spec: TopSpec, part: Part, notes: list[str]) -> list[Block]:
    """Escreve o árbitro e o chip de uma memória de uma porta."""
    chip = _sram(spec, part, notes) if part.kind == "sram" else _emulated(part)
    return [_arbiter(spec, part), chip]


def _decoders(spec: TopSpec, several: list[Part]) -> list[Block]:
    """Escreve os decodificadores de faixas das duas portas de RAM."""
    window = max(
        memory.MIN_WINDOW_BITS, memory.cache_window_bits(spec.platform)
    )
    count = len(several)
    widths = {
        "high": count - 1,
        "data_high": 32 * count - 1,
        "line_high": 96 * count - 1,
    }
    fields = {
        "slaves": count,
        "window": window,
        "base_kib": (several[0].base % (1 << window)) // 1024,
        "sizes": ", ".join(str(p.size // 1024) for p in several),
        "late": ", ".join(["true"] * count),
    }
    names = ["data_range"]
    if fetches(spec):
        names.append("data_fetch")
    found = [
        Block(
            backends.template(f"{name}_signals")
            .format(**widths)
            .rstrip()
            .split("\n"),
            backends.template(f"{name}_body").format(**fields),
        )
        for name in names
    ]
    if not fetches(spec):
        tie = (
            "\t-- A busca de instrução não alcança a RAM.\n"
            "\tri_ready <= '0';\n\tri_rdata <= (others => '0');\n"
            "\tri_rdx <= (others => '0');\n"
        )
        found.append(Block([], tie))
    return found


def compose(spec: TopSpec, controller: Block, notes: list[str]) -> Block:
    """Junta as memórias de dados aos decodificadores de faixas.

    Parameters
    ----------
    spec : TopSpec
        O topo.
    controller : Block
        O controlador da SDRAM, quando o lado de instruções ainda não o
        escreveu; vazio caso contrário.
    notes : list of str
        Recebe os avisos.

    Returns
    -------
    Block
        Os sinais e o corpo do lado de dados.

    Raises
    ------
    InputError
        Se a placa não tem como ligar um chip.
    """
    several = data_parts(spec.platform)
    found = [*_decoders(spec, several), controller]
    for part in several:
        if part.kind == "sdram":
            found.append(_sdram_glue(spec, part))
        else:
            found += _one_port(spec, part, notes)
    return Block(
        [line for block in found for line in block.signals],
        "\n".join(block.body for block in found if block.body),
    )
