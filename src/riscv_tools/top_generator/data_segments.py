"""Compõe várias memórias de dados atrás dos decodificadores de faixas.

Um `mem_range_decoder` do Memory fica na porta de dados de memória de
dados do SoC e outro, só com `fetch`, na de instruções. Cada memória
recebe o endereço menos o início da própria faixa. A SDRAM, que tem uma
ponte por porta no seu árbitro, liga-se direto aos dois, a SRAM vai ao
subsistema dela e a memória de dados emulada, de uma porta, passa pelo
`ram_port_arbiter`. As faces do SoC são `rd_` e `ri_`, os barramentos
dos decodificadores `rsd_` e `rsi_`, as da SDRAM `sdd_` e `sdi_`, as da
SRAM `sxd_` e `sxi_`, e o chip emulado da memória na posição `n` é
`cm<n>_`.

Todo chip de RAM só troca o dado lido na borda do avanço, então os
decodificadores têm `late_rdata` em todas as faixas e `late_outside`.
"""

from riscv_tools.memory_choice import memory, sram_split
from riscv_tools.memory_map.expressions import evaluate
from riscv_tools.memory_map.parts import Part, contiguous, data_parts
from riscv_tools.top_generator import backends, lut
from riscv_tools.top_generator.address import minus
from riscv_tools.top_generator.segments import HOLE_WAIT, Block
from riscv_tools.top_generator.spec import TopSpec

# A face de instruções do árbitro quando a busca não alcança a memória
# de dados.
_NO_FETCH = (
    "i_b_addr => (others => '0'), i_b_rden => '0', i_b_line => '0', "
    "i_b_advance => '0',\n\t\t\to_b_ready => open, o_b_rdata => open, "
    "o_b_rdata_x => open"
)


def fetches(spec: TopSpec) -> bool:
    """Diz se a busca de instrução alcança a memória de dados.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    bool
        O `fetch` do lado de dados.
    """
    entry = spec.platform["memory"]["data"]
    return bool(entry.get("fetch"))


def _slice(index: int, width: int) -> tuple[int, int]:
    """Dá os bits de um escravo num barramento concatenado."""
    return width * index + width - 1, width * index


def _offset(part: Part) -> int:
    """Dá o byte do chip onde o segmento começa, 0 sem `offset`."""
    return 0 if part.offset is None else evaluate(part.offset)


def _chip_glue(
    spec: TopSpec, index: int, delta: int, chip: str, title: str
) -> Block:
    """Liga uma faixa às faces de um chip com as duas portas.

    `chip` é o prefixo do chip (`sd` ou `sx`): `<chip>d_` é a face de
    dados e `<chip>i_` a de instruções, que só existe com `fetch`.
    """
    high, low = _slice(index, 32)
    x_high, x_low = _slice(index, 96)
    d, i = f"{chip}d", f"{chip}i"
    body = (
        f"\t-- Memória de dados {index}, {title}.\n"
        f"\t{d}_addr <= {minus('rsd_addr', delta)};\n"
        f"\t{d}_wdata <= rsd_wdata;\n"
        f"\t{d}_be <= rsd_be;\n"
        f"\t{d}_rden <= rsd_rden({index});\n"
        f"\t{d}_wren <= rsd_wren({index});\n"
        f"\t{d}_line <= rsd_line;\n"
        f"\t{d}_wdx <= rsd_wdx;\n"
        f"\t{d}_adv <= rsd_adv({index});\n"
        f"\trsd_ready({index}) <= {d}_ready;\n"
        f"\trsd_rdata({high} downto {low}) <= {d}_rdata;\n"
        f"\trsd_rdx({x_high} downto {x_low}) <= {d}_rdx;\n"
    )
    if fetches(spec):
        body += (
            f"\t{i}_addr <= {minus('rsi_addr', delta)};\n"
            f"\t{i}_rden <= rsi_rden({index});\n"
            f"\t{i}_line <= rsi_line;\n"
            f"\t{i}_adv <= rsi_adv({index});\n"
            f"\trsi_ready({index}) <= {i}_ready;\n"
            f"\trsi_rdata({high} downto {low}) <= {i}_rdata;\n"
            f"\trsi_rdx({x_high} downto {x_low}) <= {i}_rdx;\n"
        )
    return Block([], body)


def _sdram_glue(spec: TopSpec, part: Part) -> Block:
    """Liga as pontes da SDRAM aos decodificadores."""
    # O byte do chip é o `offset` mais a posição dentro da faixa.
    delta = part.base - _offset(part)
    title = "SDRAM: as pontes recebem o endereço já no chip"
    return _chip_glue(spec, part.index, delta, "sd", title)


def _arbiter(spec: TopSpec, part: Part) -> Block:
    """Escreve o árbitro de um chip de uma porta e os endereços dele."""
    i = part.index
    high, low = _slice(i, 32)
    x_high, x_low = _slice(i, 96)
    fetch = _NO_FETCH
    lines = f"\tdm{i}_addr <= {minus('rsd_addr', part.base)};\n"
    if fetches(spec):
        lines += f"\tim{i}_addr <= {minus('rsi_addr', part.base)};\n"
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


def _emulated(spec: TopSpec, part: Part) -> Block:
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
    body = backends.template("data_emulated_body").format(**fields)
    if part.storage == "lut":
        style = lut.ram_style(spec.has_mlab)
        label = f"dm{part.index}_store_inst"
        found = fields | {"style": style}
        body = lut.swap(body, label, "lut_data_store", **found)
    return Block(signals.rstrip().split("\n"), body)


def _sram_glue(spec: TopSpec, part: Part) -> Block:
    """Liga a faixa da SRAM às faces do subsistema do chip."""
    use = sram_split.uses(spec.platform)["data"]
    title = "SRAM: as faces recebem o endereço já no chip"
    return _chip_glue(spec, part.index, part.base - use.offset, "sx", title)


def _decoders(spec: TopSpec, several: list[Part]) -> list[Block]:
    """Escreve os decodificadores de faixas das duas portas de dados."""
    window = max(
        memory.MIN_WINDOW_BITS, memory.cache_window_bits(spec.platform)
    )
    count = len(several)
    widths = {
        "high": count - 1,
        "data_high": 32 * count - 1,
        "line_high": 96 * count - 1,
    }
    starts = [(p.base % (1 << window)) // 1024 for p in several]
    # Em endereços seguidos e na ordem da lista o decodificador deduz as
    # faixas dos tamanhos; senão cada uma leva o seu início, e o que
    # fica entre elas é um buraco que lê zero e descarta a escrita.
    loose = ""
    if not contiguous(several):
        listed = ", ".join(str(start) for start in starts)
        loose = f"bases_kib => ({listed}), hole_wait => {HOLE_WAIT}, "
    fields = {
        "slaves": count,
        "window": window,
        "base_kib": min(starts),
        "loose": loose,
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
            "\t-- A busca de instrução não alcança a memória de dados.\n"
            "\tri_ready <= '0';\n\tri_rdata <= (others => '0');\n"
            "\tri_rdx <= (others => '0');\n"
        )
        found.append(Block([], tie))
    return found


def compose(spec: TopSpec, controller: Block) -> Block:
    """Junta as memórias de dados aos decodificadores de faixas.

    Parameters
    ----------
    spec : TopSpec
        O topo.
    controller : Block
        O controlador da SDRAM, quando o lado de instruções ainda não o
        escreveu; vazio caso contrário.

    Returns
    -------
    Block
        Os sinais e o corpo do lado de dados.
    """
    several = data_parts(spec.platform)
    found = [*_decoders(spec, several), controller]
    for part in several:
        if part.kind == "sdram":
            found.append(_sdram_glue(spec, part))
        elif part.kind == "sram":
            found.append(_sram_glue(spec, part))
        else:
            found += [_arbiter(spec, part), _emulated(spec, part)]
    return Block(
        [line for block in found for line in block.signals],
        "\n".join(block.body for block in found if block.body),
    )
