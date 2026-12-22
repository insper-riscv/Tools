"""As várias memórias de cada lado de uma plataforma lida.

Quem trata um lado como uma só memória usa as regiões e a seção
`memory`, que vêm do primeiro segmento e do envelope. Quem precisa de
cada memória (o topo, a placa, o cabimento e as imagens) pergunta aqui:
`parts` as de instruções e `data_parts` as de dados. Com um segmento só
a lista é vazia, e o caminho de uma memória fica o mesmo.
"""

from dataclasses import dataclass
from itertools import pairwise
from typing import Any, cast

from riscv_tools.mapping_access import subdict
from riscv_tools.memory_map.direct import DIRECT_TYPE, window_end
from riscv_tools.memory_map.expressions import evaluate
from riscv_tools.memory_map.flash_origin import flash_storage
from riscv_tools.memory_map.segments import SEGMENTS_KEY

# Menos memórias que isto é o caminho de uma só.
_SEVERAL = 2
# O dispositivo da placa de cada tipo que é um chip.
_DEVICE = {"flash": "nor", "sdram": "sdram", "sram": "sram"}


@dataclass(frozen=True)
class Extent:
    """Onde uma memória fica no mapa.

    Parameters
    ----------
    base : int
        O primeiro endereço de byte no mapa.
    size : int
        Os bytes.
    offset : int or str or None
        O byte do chip onde o segmento começa (`sdram`), como escrito.
    """

    base: int
    size: int
    offset: int | str | None = None


@dataclass(frozen=True)
class Part:
    """Uma das várias memórias de um lado.

    As propriedades `base`, `size` e `offset` leem o `extent`.

    Parameters
    ----------
    index : int
        A posição na lista; a 0 é a da cache dos dados e, nas
        instruções, a do boot e dos bancos.
    kind : str
        `emulated`, `flash`, `sdram`, `sram` ou, na primeira de
        instruções, `onchip`.
    extent : Extent
        Onde a memória fica: a base, os bytes e o `offset` no chip.
    latency : dict of {str: Any}
        `first` e `next` da memória emulada; vazio sem eles.
    data : bool
        A memória é de dados.
    storage : str, optional
        `block` ou `lut`, onde o FPGA guarda a memória emulada.
    """

    index: int
    kind: str
    extent: Extent
    latency: dict[str, Any]
    data: bool = False
    storage: str = "block"

    @property
    def base(self) -> int:
        """Dá o primeiro endereço de byte da memória no mapa."""
        return self.extent.base

    @property
    def size(self) -> int:
        """Dá os bytes da memória."""
        return self.extent.size

    @property
    def offset(self) -> int | str | None:
        """Dá o byte do chip onde o segmento começa, como escrito."""
        return self.extent.offset

    @property
    def end(self) -> int:
        """Dá o primeiro endereço depois da memória.

        Returns
        -------
        int
            `base + size`; na memória dentro do núcleo, o fim da janela
            direta, que ela ocupa inteira.
        """
        end = self.base + self.size
        return window_end(end) if self.direct else end

    @property
    def device(self) -> str | None:
        """Dá o chip da placa que a memória é.

        Returns
        -------
        str or None
            `nor`, `sdram` ou `sram`; None na memória de blocos da FPGA.
        """
        return _DEVICE.get(self.kind)

    @property
    def direct(self) -> bool:
        """Diz se o núcleo lê a memória pela porta direta.

        Returns
        -------
        bool
            Verdadeiro na memória `onchip` de instruções, que só a
            primeira pode ser.
        """
        return self.kind == DIRECT_TYPE and not self.data

    @property
    def _first_on_bus_blocks(self) -> bool:
        """Diz se é a 1a de instruções, em blocos no barramento."""
        return not (self.index or self.data or self.direct)

    @property
    def storage_origin(self) -> int:
        """Dá o endereço que a primeira palavra do armazenamento tem.

        Returns
        -------
        int
            A origem de `flash_storage` na primeira memória de
            instruções, de onde o `.mif` do programa também conta; 0 nas
            demais e na memória dentro do núcleo.
        """
        if not self._first_on_bus_blocks:
            return 0
        return flash_storage(self.base, self.size).origin

    @property
    def storage_bytes(self) -> int:
        """Dá os bytes de bloco da FPGA de uma memória emulada.

        A primeira memória de instruções é dimensionada como a memória
        de instruções única (`flash_storage`), a que fica dentro do
        núcleo vai do endereço 0 ao fim dela, e as demais, e todas as de
        dados, são endereçadas pelo deslocamento dentro delas.

        Returns
        -------
        int
            A menor potência de dois que cobre o que se endereça.
        """
        if self._first_on_bus_blocks:
            return flash_storage(self.base, self.size).size
        needed = self.end if self.direct else self.size
        return 1 << (needed - 1).bit_length()


def _listed(platform: dict[str, Any], side: str) -> list[Part]:
    """Lista as memórias de um lado quando há mais de uma."""
    sides = cast("dict[str, Any]", platform.get(SEGMENTS_KEY) or {})
    listed = cast("list[dict[str, Any]]", sides.get(side) or [])
    if len(listed) < _SEVERAL:
        return []
    return [
        Part(
            index,
            str(seg["type"]),
            Extent(
                evaluate(seg["base"]), evaluate(seg["size"]), seg.get("offset")
            ),
            subdict(seg, "latency"),
            side == "data",
            str(seg.get("storage", "block")),
        )
        for index, seg in enumerate(listed)
    ]


def parts(platform: dict[str, Any]) -> list[Part]:
    """Lista as memórias de instrução quando há mais de uma.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma lida.

    Returns
    -------
    list of Part
        As memórias, na ordem do arquivo, a primeira a de menor
        endereço; vazia com uma só.
    """
    return _listed(platform, "instructions")


def data_parts(platform: dict[str, Any]) -> list[Part]:
    """Lista as memórias de dados quando há mais de uma.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma lida.

    Returns
    -------
    list of Part
        As memórias, na ordem do arquivo, com os endereços que cada
        uma tem; vazia com uma só.
    """
    return _listed(platform, "data")


def contiguous(several: list[Part]) -> bool:
    """Diz se cada memória começa onde a anterior da lista termina.

    Parameters
    ----------
    several : list of Part
        As memórias.

    Returns
    -------
    bool
        True sem buracos e na ordem dos endereços.
    """
    return all(a.end == b.base for a, b in pairwise(several))


def host_part(platform: dict[str, Any]) -> Part | None:
    """Acha a memória de dados das palavras do hospedeiro e da pilha.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma lida.

    Returns
    -------
    Part or None
        A memória de maior endereço, a última quando elas estão em
        ordem; None com uma só.
    """
    return max(data_parts(platform), key=lambda p: p.base, default=None)


def program_run(platform: dict[str, Any]) -> tuple[int, int] | None:
    """Dá a faixa da memória de dados que o programa liga.

    Um programa é ligado como um bloco só, com a pilha no topo, então a
    memória de dados dele é a corrente de memórias coladas que termina
    na de maior endereço.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma lida.

    Returns
    -------
    tuple of (int, int) or None
        Base e fim da faixa; None com uma só memória de dados, que é a
        região memória de dados inteira.
    """
    ordered = sorted(data_parts(platform), key=lambda p: p.base)
    if not ordered:
        return None
    base = ordered[-1].base
    for part in reversed(ordered[:-1]):
        if part.end != base:
            break
        base = part.base
    return base, ordered[-1].end


def loose_parts(platform: dict[str, Any]) -> list[Part]:
    """Lista as memórias de dados fora de DATA que o programa liga.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma lida.

    Returns
    -------
    list of Part
        As memórias soltas, na ordem do arquivo; vazia quando as de
        dados formam uma faixa só, sem buracos.
    """
    run = program_run(platform)
    if run is None:
        return []
    return [p for p in data_parts(platform) if p.end <= run[0]]


def loose_defsyms(platform: dict[str, Any]) -> str:
    """Escreve os símbolos das memórias de dados fora de DATA.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma lida.

    Returns
    -------
    str
        ` --defsym=__data<n>=<base> --defsym=__data<n>_size=<size>` de
        cada memória que a memória de dados do programa deixa de fora,
        `n` a posição em `memory.data`; vazio quando as de dados formam
        uma faixa só, que é todo projeto de memórias seguidas.
    """
    return "".join(
        f" --defsym=__data{part.index}=0x{part.base:X}"
        f" --defsym=__data{part.index}_size=0x{part.size:X}"
        for part in loose_parts(platform)
    )


def linked_bytes(platform: dict[str, Any], size: int) -> int:
    """Dá os bytes da memória de instruções que o linker pode usar.

    Um programa é ligado como um bloco só, então ele fica no trecho sem
    buracos a partir da primeira memória.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma lida.
    size : int
        Os bytes da região memória de instruções.

    Returns
    -------
    int
        `size` com uma memória só; com várias, os bytes até o primeiro
        buraco.
    """
    several = sorted(parts(platform), key=lambda p: p.base)
    if not several:
        return size
    end = several[0].base
    for part in several:
        if part.base != end:
            break
        end = part.end
    return min(size, end - several[0].base)


def part_devices(platform: dict[str, Any]) -> list[str]:
    """Lista os chips das memórias depois da primeira de cada lado.

    As primeiras são as de `memory.instr` e `memory.data`, que quem
    pergunta já lê.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma lida.

    Returns
    -------
    list of str
        `nor`, `sdram` e `sram`, na ordem das memórias, as de instruções
        antes.
    """
    rest = parts(platform)[1:] + data_parts(platform)[1:]
    return [part.device for part in rest if part.device]


def sdram_part(platform: dict[str, Any]) -> Part | None:
    """Acha a memória de instruções na SDRAM entre várias.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma lida.

    Returns
    -------
    Part or None
        A memória; None com um segmento só ou sem nenhuma na SDRAM.
    """
    return next((p for p in parts(platform) if p.kind == "sdram"), None)


def data_sdram_part(platform: dict[str, Any]) -> Part | None:
    """Acha a memória de dados na SDRAM entre várias.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma lida.

    Returns
    -------
    Part or None
        A memória; None com um segmento só ou sem nenhuma na SDRAM.
    """
    return next((p for p in data_parts(platform) if p.kind == "sdram"), None)


def direct_window(platform: dict[str, Any]) -> int | None:
    """Dá os bytes da janela direta de uma plataforma com várias.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma lida.

    Returns
    -------
    int or None
        O fim da janela que o núcleo lê pela porta direta, quando a
        primeira de várias memórias de instrução está dentro dele; None
        nos demais casos.
    """
    several = parts(platform)
    if not several or not several[0].direct:
        return None
    return several[0].storage_bytes


def direct_vhdl_lines(platform: dict[str, Any]) -> str:
    """Escreve a janela direta no pacote do mapa.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma lida.

    Returns
    -------
    str
        O tamanho, o expoente e o fim da janela que o núcleo lê direto
        (ver `direct`), que o `config_pkg` escreve como BOOT_MEMORY e
        base da memória de instruções; vazio sem ela.
    """
    window = direct_window(platform)
    if window is None:
        return ""
    return (
        "\t-- Janela que o núcleo lê pela porta direta: o boot e a\n"
        "\t-- primeira memória de instruções. É a BOOT_MEMORY do\n"
        "\t-- config_pkg, e a memória de instruções dele começa no fim dela.\n"
        f"\tconstant DIRECT_MEMORY_SIZE_BYTES : positive := {window};\n"
        "\tconstant DIRECT_MEMORY_BITS       : natural  := "
        f"{(window - 1).bit_length()};\n"
        "\tconstant DIRECT_MEMORY_END_KIB    : natural  := "
        f"{window // 1024};\n"
    )
