"""Escreve as memórias dentro do núcleo no topo da placa.

O núcleo alcança por portas diretas a memória de instruções e a de dados
que não estão no barramento, e o topo dá a elas blocos do FPGA. A
memória de instruções é sozinha, em portas próprias do SoC, ou é a
primeira de várias: então o SoC a recebe junto do bloco do boot como uma
só BOOT_MEMORY (ver `riscv_tools.memory_map.direct`).
"""

from riscv_tools.memory_map.parts import direct_window
from riscv_tools.top_generator import backends
from riscv_tools.top_generator.segments import Block
from riscv_tools.top_generator.spec import (
    TopSpec,
    external,
    flash_ctrl_index,
)

FETCH_PORTS = (
    "i_rom_data => rom_data",
    "o_rom_addr2 => rom_addr2",
    "o_rom_rden2 => rom_rden2",
    "i_rom_data2 => rom_data2",
)
RAM_PORTS = (
    "o_ram_en => ram_en",
    "o_ram_wren => ram_wren",
    "o_ram_rden => ram_rden",
    "o_ram_addr => ram_addr",
    "o_ram_wdata => ram_wdata",
    "o_ram_byteena => ram_byteena",
    "i_ram_rdata => ram_rdata",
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
        Verdadeiro quando a FLASH não está no barramento.
    """
    return "rom" not in external(spec)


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
    if "ram" not in external(spec):
        ports += RAM_PORTS
    return ports


def _instructions(size: str, halt: str, fetched: str) -> Block:
    """Escreve o bloco das instruções dentro do núcleo."""
    fields = {"size": size, "halt": halt, "fetched": fetched}
    signals = backends.template("direct_signals").format(**fields)
    return Block(
        signals.rstrip().split("\n"),
        backends.template("direct_body").format(**fields),
    )


def first_of_several() -> Block:
    """Escreve a primeira de várias memórias, dentro do núcleo.

    Returns
    -------
    Block
        O bloco do tamanho da janela direta, a escolha entre ele e o do
        boot, que leva o dado ao SoC, e o seu pedido de reset
        `em0_halt`.
    """
    size = "DIRECT_MEMORY_SIZE_BYTES"
    found = _instructions(size, "em0_halt", "direct_data")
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
        O bloco das instruções sem FLASH no barramento e o dos dados sem
        RAM nele; vazio com tudo no barramento.
    """
    found: list[Block] = []
    if has_core_rom(spec):
        found.append(
            _instructions("FLASH_STORAGE_BYTES", "flash_halt", "rom_data")
        )
    if "ram" not in external(spec):
        signals = backends.template("core_ram_signals").rstrip().split("\n")
        found.append(Block(signals, backends.template("core_ram_body")))
    return Block(
        [line for block in found for line in block.signals],
        "\n".join(block.body for block in found),
    )
