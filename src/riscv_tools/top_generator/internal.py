"""Escreve as memórias dentro do núcleo no topo da placa.

O núcleo alcança por portas diretas a memória de instruções e a de dados
que não estão no barramento, e o topo dá a elas blocos do FPGA. A
memória de instruções é sozinha, em portas próprias do SoC, ou é a
primeira de várias: então o SoC a recebe junto do bloco do boot como uma
só BOOT_MEMORY (ver `riscv_tools.memory_map.direct`).
"""

from typing import Any

from riscv_tools.memory_map.parts import Part, direct_window
from riscv_tools.top_generator import backends, lut
from riscv_tools.top_generator.segments import Block
from riscv_tools.top_generator.spec import (
    TopSpec,
    external,
    flash_ctrl_index,
)

FETCH_PORTS = (
    "i_imem_data => rom_data",
    "o_imem_addr2 => rom_addr2",
    "o_imem_rden2 => rom_rden2",
    "i_imem_data2 => rom_data2",
)
RAM_PORTS = (
    "o_dmem_en => data_en",
    "o_dmem_wren => data_wren",
    "o_dmem_rden => data_rden",
    "o_dmem_addr => data_addr",
    "o_dmem_wdata => data_wdata",
    "o_dmem_byteena => data_byteena",
    "i_dmem_rdata => data_rdata",
)
# Respostas de um controlador de FLASH sem chip para comandar.
_NO_CHIP = (
    "\t-- Sem chip que o controlador de FLASH comande, ele responde parado.\n"
    "\tfcmd_busy <= '0';\n"
    "\tfcmd_wel <= '0';\n"
    "\tfcmd_refused <= '0';\n"
    "\tfcmd_buf_idx <= (others => '0');\n"
    "\tfcmd_inval_valid <= '0';\n"
    "\tfcmd_inval_first <= (others => '0');\n"
    "\tfcmd_inval_last <= (others => '0');\n"
)
_NO_CHIP_SIGNALS = (
    "\tsignal fcmd_valid, fcmd_busy, fcmd_wel, fcmd_refused, "
    "fcmd_inval_valid : std_logic;",
    "\tsignal fcmd_op : std_logic_vector(2 downto 0);",
    "\tsignal fcmd_addr, fcmd_buf_data, fcmd_inval_first, fcmd_inval_last"
    " : std_logic_vector(31 downto 0);",
    "\tsignal fcmd_buf_idx : std_logic_vector(5 downto 0);",
)


def has_core_rom(spec: TopSpec) -> bool:
    """Diz se o lado de instruções inteiro fica dentro do núcleo.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    bool
        Verdadeiro quando a memória de instruções não está no
        barramento.
    """
    return "instr" not in external(spec)


def soc_ports(spec: TopSpec) -> list[str]:
    """Monta as portas do SoC das memórias dentro do núcleo.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    list of str
        As portas diretas das instruções (sozinhas ou da primeira de
        várias) e as dos dados; vazia com tudo no barramento.
    """
    ports: list[str] = []
    if has_core_rom(spec):
        ports += FETCH_PORTS
    elif direct_window(spec.platform) is not None:
        ports += FETCH_PORTS[1:]
    if "data" not in external(spec):
        ports += RAM_PORTS
    return ports


def _in_logic(spec: TopSpec, key: str) -> bool:
    """Diz se a memória única `rom` ou `ram` fica em lógica."""
    memory: dict[str, Any] = spec.platform.get("memory") or {}
    entry: dict[str, Any] = memory.get(key) or {}
    return entry.get("storage") == "lut"


def _instructions(
    size: str, halt: str, fetched: str, style: str | None = None
) -> Block:
    """Escreve o bloco das instruções dentro do núcleo.

    Com `style`, o armazenamento é a `lut_flash` do Memory nesse estilo
    de RAM em lógica, e não o bloco de memória de dados da `flash`.
    """
    fields = {"size": size, "halt": halt, "fetched": fetched}
    signals = backends.template("direct_signals").format(**fields)
    body = backends.template("direct_body").format(**fields)
    if style is not None:
        body = lut.swap(
            body,
            "direct_store_inst",
            "lut_direct_store",
            style=style,
            size=size,
            fetched=fetched,
        )
    return Block(signals.rstrip().split("\n"), body)


def first_of_several(spec: TopSpec, part: Part) -> Block:
    """Escreve a primeira de várias memórias, dentro do núcleo.

    Parameters
    ----------
    spec : TopSpec
        O topo.
    part : Part
        A memória, que fica em lógica com `storage: lut`.

    Returns
    -------
    Block
        O bloco do tamanho da janela direta, a escolha entre ele e o do
        boot, que leva o dado ao SoC, e o seu pedido de reset
        `em0_halt`.
    """
    size = "DIRECT_MEMORY_SIZE_BYTES"
    style = lut.ram_style(spec.has_mlab) if part.storage == "lut" else None
    found = _instructions(size, "em0_halt", "direct_data", style)
    signals = [
        *found.signals,
        "\tsignal boot_q, direct_data : std_logic_vector(31 downto 0);",
        "\tsignal direct_sel : std_logic;",
    ]
    mux = backends.template("direct_mux").format(size=size)
    return Block(signals, f"{found.body}\n{mux}")


def no_flash_chip(spec: TopSpec, commanded: bool) -> Block:
    """Para o controlador de FLASH que não tem chip para comandar.

    Parameters
    ----------
    spec : TopSpec
        O topo.
    commanded : bool
        Um dos backends já recebe os comandos.

    Returns
    -------
    Block
        Os sinais e as respostas em zero quando a primeira de várias
        memórias está dentro do núcleo, a plataforma tem o controlador e
        nenhum backend o atende; vazio nos demais casos.
    """
    if (
        commanded
        or direct_window(spec.platform) is None
        or flash_ctrl_index(spec) is None
    ):
        return Block([], "")
    return Block(list(_NO_CHIP_SIGNALS), _NO_CHIP)


def blocks(spec: TopSpec) -> Block:
    """Escreve os lados que ficam inteiros dentro do núcleo.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    Block
        O bloco das instruções sem memória de instruções no barramento e
        o dos dados sem memória de dados nele; vazio com tudo no
        barramento.
    """
    found: list[Block] = []
    style = lut.ram_style(spec.has_mlab)
    if has_core_rom(spec):
        found.append(
            _instructions(
                "INSTR_STORAGE_BYTES",
                "flash_halt",
                "rom_data",
                style if _in_logic(spec, "instr") else None,
            )
        )
    if "data" not in external(spec):
        signals = backends.template("core_ram_signals").rstrip().split("\n")
        body = backends.template("core_ram_body")
        if _in_logic(spec, "data"):
            body = lut.swap(
                body, "core_ram_inst", "lut_core_ram_store", style=style
            )
        found.append(Block(signals, body))
    return Block(
        [line for block in found for line in block.signals],
        "\n".join(block.body for block in found),
    )


def boot_lines(spec: TopSpec, fetched: str) -> list[str]:
    """Escreve a instância da BOOT_MEMORY.

    Parameters
    ----------
    spec : TopSpec
        O topo.
    fetched : str
        O sinal que recebe o dado lido pela busca.

    Returns
    -------
    list of str
        O bloco do FPGA lido pela busca de instrução, ou, com
        `storage: lut` na BOOT_MEMORY, a ROM em lógica com o mesmo
        conteúdo.
    """
    regions: list[dict[str, Any]] = spec.platform["regions"]
    if regions[0].get("storage") == "lut":
        text = backends.template("lut_boot_store").format(fetched=fetched)
        return [*text.rstrip().split("\n"), ""]
    return [
        "\t-- Boot memory: bloco do FPGA lido pela busca de instrução.",
        "\tboot_inst : entity work.boot_memory",
        "\t\tgeneric map (size_bytes => BOOT_MEMORY_SIZE_BYTES)",
        "\t\tport map (",
        "\t\t\ti_address => if_addr(log2_exact(BOOT_MEMORY_SIZE_BYTES) - 3 "
        "downto 0), i_clk => clk_fetch,",
        "\t\t\ti_rden => if_rden, i_wren => '0', "
        f"i_data => (others => '0'), o_q => {fetched}",
        "\t\t);",
        "",
    ]
