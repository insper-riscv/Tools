"""Os tipos de periférico que `peripherals` aceita em `kind`.

Um periférico sem `kind` é uma janela simples (`base` e `size`). Com um
`kind` ele é um destes, e este é o único lugar que os lista.

- `gpio` e `seg_display` levam `base` e `groups`, nunca `size`, porque a
  janela vem dos grupos.
- `timer` leva `base` e `size`, que é de pelo menos 32 bytes.
- Os tipos externos (`EXTERNAL`) são os periféricos do repositório
  `Peripherals` que o topo gerado de uma placa instancia ao lado do SoC.
  Cada um leva `base`, `size` (opcional, pelo menos os registradores da
  entidade) e os campos da entrada dele aqui, e tem os pinos de um papel
  da placa (`role`).
"""

from dataclasses import dataclass, field
from typing import Any

from riscv_tools.memory_map.kind_fields import (
    FieldSpec,
    Limits,
    bools,
    ints,
    ranged,
)

KIND_TIMER = "timer"
# Entidades com relógio de pixel (`i_pixel_clk`) e `i_byteena`.
PIXEL_ENTITIES = frozenset({"video", "hdmi_tx", "hdmi_tmds_tx"})
# Entidades que levam também o relógio serial de 5 vezes o do pixel.
SERIAL_ENTITIES = frozenset({"hdmi_tmds_tx"})
# Entidades que um kind registra e o `Peripherals` não tem, com o motivo
# da recusa; o topo falha com ele em vez de inventar as portas.
MISSING_ENTITIES: dict[str, str] = {}
GROUP_KINDS = ("gpio", "seg_display")
# A palavra de registrador, em bytes: a janela é 4 << bits do endereço.
WORD_BYTES = 4


@dataclass(frozen=True)
class BusPin:
    """Um sinal de um papel da placa.

    Parameters
    ----------
    name : str
        O nome no papel do `board.yaml` (`clk`, `dat`).
    direction : str
        `in`, `out` ou `inout`, visto do topo da placa.
    required : bool
        Se o papel precisa nomeá-lo.
    width : int
        Os bits do sinal na entidade; 0 quando a placa ou a plataforma
        diz quantos são.
    """

    name: str
    direction: str
    required: bool = True
    width: int = 1


@dataclass(frozen=True)
class Variant:
    """Uma entidade do `Peripherals` que um tipo pode representar.

    Parameters
    ----------
    entity : str
        A entidade que o topo instancia.
    addr_bits : int
        Os bits do endereço de palavra que a entidade recebe.
    pins : tuple of BusPin
        Os pinos que a entidade precisa na placa.
    clock_generic : str
        O genérico que recebe o clock do núcleo em hertz; vazio quando a
        entidade não tem.
    """

    entity: str
    addr_bits: int
    pins: tuple[BusPin, ...] = ()
    clock_generic: str = ""

    @property
    def window(self) -> int:
        """Dá os bytes de registradores da entidade.

        Returns
        -------
        int
            Uma palavra para cada endereço que a entidade decodifica.
        """
        return WORD_BYTES << self.addr_bits


@dataclass(frozen=True)
class ExternalKind:
    """Um periférico do `Peripherals` que fica fora do SoC.

    Parameters
    ----------
    name : str
        O `kind` como escrito.
    role : str
        O papel da placa cujos pinos ele usa, uma chave de `buses` no
        `board.yaml`, ou `video` para a saída de vídeo.
    irq : bool
        Se a entidade tem uma linha de interrupção para o PLIC.
    variants : dict of {str: Variant}
        As entidades, pelo valor de `variant_field`; a chave é vazia
        para um tipo com uma entidade só.
    variant_field : str
        O campo que escolhe a entidade (`device`, `chip`); vazio quando
        há só uma.
    default_variant : str
        O valor tomado quando o campo não é escrito; vazio quando o
        campo é obrigatório.
    fields : tuple of FieldSpec
        Os demais campos que a entrada aceita.
    """

    name: str
    role: str
    irq: bool
    variants: dict[str, Variant]
    variant_field: str = ""
    default_variant: str = ""
    fields: tuple[FieldSpec, ...] = field(default_factory=tuple)

    def variant(self, item: dict[str, Any]) -> Variant | None:
        """Escolhe a entidade de um periférico.

        Parameters
        ----------
        item : dict of {str: Any}
            Uma entrada de `peripherals`.

        Returns
        -------
        Variant or None
            A entidade; None quando `variant_field` falta e não tem
            padrão, ou não nomeia nenhuma das entidades.
        """
        if not self.variant_field:
            return self.variants[""]
        key = str(item.get(self.variant_field, self.default_variant))
        return self.variants.get(key)


_IN = "in"
_OUT = "out"
_IO = "inout"


def _pins(spec: str) -> tuple[BusPin, ...]:
    """Escreve os pinos de um papel a partir de um texto curto.

    Parameters
    ----------
    spec : str
        Nomes separados por espaços, cada um com um prefixo para a
        direção (`>` saída, `<` entrada, `=` inout), um `:` opcional com
        a largura em bits (1 quando não escrito, 0 para uma variável) e
        um `?` ao final quando opcional.

    Returns
    -------
    tuple of BusPin
        Os pinos, na ordem escrita.
    """
    way = {">": _OUT, "<": _IN, "=": _IO}
    out: list[BusPin] = []
    for word in spec.split():
        optional = word.endswith("?")
        name, _, width = word.lstrip("<>=").rstrip("?").partition(":")
        bits = int(width) if width else 1
        out.append(BusPin(name, way[word[0]], not optional, bits))
    return tuple(out)


def _one(
    entity: str, bits: int, pins: str, clock: str = ""
) -> dict[str, Variant]:
    """Faz a tabela de um tipo que tem uma entidade só.

    Parameters
    ----------
    entity : str
        A entidade.
    bits : int
        Os bits do endereço de palavra dela.
    pins : str
        Os pinos, como `_pins` os lê.
    clock : str
        O genérico do clock, se houver.

    Returns
    -------
    dict of {str: Variant}
        A tabela, com a chave vazia.
    """
    return {"": Variant(entity, bits, _pins(pins), clock)}


# Campos de modo e de framebuffer que o `hdmi_tx` e o `hdmi_tmds_tx`
# compartilham.
_VIDEO_FIELDS = (
    *ints("fb_width fb_height scale", 1),
    FieldSpec(
        "pixel_format",
        "choice",
        "pixel_format",
        choices=("indexed", "direct"),
    ),
    *ints("h_visible h_sync v_visible v_sync", 1),
    *ints("h_front_porch h_back_porch v_front_porch v_back_porch"),
    *bools("h_sync_positive v_sync_positive"),
    *ints("mode_id pixel_clock_khz"),
)

EXTERNAL: dict[str, ExternalKind] = {
    kind.name: kind
    for kind in (
        ExternalKind(
            "ps2",
            "ps2",
            True,
            {
                "keyboard": Variant("ps2_keyboard", 2, _pins("=clk =dat")),
                "mouse": Variant("ps2_mouse_top", 3, _pins("=clk =dat")),
            },
            "device",
            "keyboard",
            fields=(
                *ints("rx_fifo_depth", 1, ("keyboard",)),
                *ints("filter_cycles inhibit_cycles timeout_cycles", 1),
                *ints(
                    "init_timeout_cycles packet_timeout_cycles",
                    1,
                    ("mouse",),
                ),
            ),
        ),
        ExternalKind(
            "video",
            "video",
            False,
            _one("video", 16, ""),
        ),
        ExternalKind(
            "sd_spi",
            "sd",
            True,
            _one("sd_spi", 3, ">clk =cmd =dat:4", "clock_hz"),
            fields=ints("init_sclk_hz rx_fifo_depth tx_fifo_depth", 1),
        ),
        ExternalKind(
            "sd_native",
            "sd",
            True,
            _one("sd_native", 4, ">clk =cmd =dat:4", "clock_hz"),
            fields=ints("init_clk_hz default_timeout input_sync_stages", 1),
        ),
        ExternalKind(
            "ir",
            "ir",
            True,
            _one("ir_receiver", 3, "<rxd", "clock_hz"),
            fields=(
                *ints("tolerance_percent"),
                *ints("glitch_us timeout_us fifo_depth", 1),
                *bools("opt_raw active_low"),
            ),
        ),
        ExternalKind(
            "lcd",
            "lcd",
            True,
            _one("lcd", 3, "=data:8 >rs >rw >en >power >blon?", "clock_hz"),
            fields=(
                *ints("fifo_depth", 1),
                *bools("opt_rw auto_start"),
                *ints(
                    "setup_ns pulse_ns hold_ns power_up_us exec_us "
                    "exec_long_us busy_timeout_us"
                ),
            ),
        ),
        ExternalKind(
            "usb",
            "usb",
            True,
            _one(
                "usb_bridge",
                4,
                ">addr:2 =data:16 >cs_n >rd_n >wr_n >rst_n <int <dreq? >dack?",
            ),
            fields=(
                *(
                    ranged(name, 0, 255)
                    for name in (
                        "setup_cycles",
                        "pulse_cycles",
                        "recovery_cycles",
                    )
                ),
                *bools("int_active_low"),
            ),
        ),
        ExternalKind(
            "i2c",
            "i2c",
            True,
            _one("i2c_master", 3, "=scl =sda", "clock_hz"),
            fields=ints("scl_hz", 1),
        ),
        ExternalKind(
            "audio",
            "audio",
            True,
            _one(
                "audio",
                4,
                ">xck >bclk >adclrck <adcdat >daclrck >dacdat",
                "clock_hz",
            ),
            # O generic `master` fica fora: a ligação do topo é a do
            # mestre, que dirige os três relógios do codec.
            fields=(
                *ints(
                    "xck_hz sample_rate slot_bits word_bits "
                    "tx_fifo_depth rx_fifo_depth tone_hz",
                    1,
                ),
                *ints("tone_amp"),
                *bools("opt_tone auto_start"),
            ),
        ),
        ExternalKind(
            "eth",
            "eth",
            True,
            {
                "mii": Variant(
                    "eth",
                    6,
                    _pins(
                        "<rx_clk <rxd:4 <rx_dv <rx_er <tx_clk >txd:4 >tx_en "
                        ">tx_er >mdc =mdio <int_n? >rst_n"
                    ),
                    "clock_hz",
                ),
                # RGMII: TX_EN e RX_DV levam TX_CTL e RX_CTL (duas
                # bordas), e o relógio de envio sai por GTX_CLK.
                "rgmii": Variant(
                    "eth_rgmii_mac",
                    6,
                    _pins(
                        ">gtx_clk <rx_clk <rxd:4 <rx_dv >txd:4 >tx_en >mdc "
                        "=mdio <int_n? >rst_n"
                    ),
                    "clock_hz",
                ),
            },
            "mode",
            "mii",
            fields=(
                FieldSpec(
                    "shifted_txc",
                    "bool",
                    "shifted_txc",
                    "mac",
                    only=("rgmii",),
                ),
                FieldSpec("phy_addr", "int", "phy_addr", "mdio"),
                FieldSpec("mdc_hz", "int", "mdc_hz", "mdio"),
                FieldSpec("poll_cycles", "int", "poll_cycles", "mdio"),
                FieldSpec(
                    "tx_buffer_addr_bits",
                    "int",
                    "tx_buffer_addr_bits",
                    "mac",
                ),
                FieldSpec(
                    "rx_buffer_addr_bits",
                    "int",
                    "rx_buffer_addr_bits",
                    "mac",
                ),
                FieldSpec(
                    "rx_fifo_addr_bits", "int", "rx_fifo_addr_bits", "mac"
                ),
                FieldSpec("sync_stages", "int", "sync_stages", "mac"),
                FieldSpec("reset_cycles", "int", "reset_cycles", "mac"),
            ),
        ),
        ExternalKind(
            "hdmi",
            "hdmi",
            True,
            _one(
                "hdmi_tx",
                16,
                ">d:24 >clk >de >hs >vs <int =scl =sda",
                "clock_hz",
            ),
            fields=(
                *_VIDEO_FIELDS,
                *bools("opt_init init_auto_start"),
                FieldSpec("init_table", "hex", "init_table"),
                FieldSpec("audio_init_table", "hex", "audio_init_table"),
                FieldSpec("i2c_dev_addr", "addr7", "i2c_dev_addr"),
                *ints("scl_hz", 1),
                *bools("int_active_low"),
            ),
        ),
        ExternalKind(
            "hdmi_audio",
            "hdmi_audio",
            True,
            _one("hdmi_audio", 4, ">mclk >sclk >lrclk >i2s0", "clock_hz"),
            fields=(
                FieldSpec("sample_rate", "int", "sample_rate"),
                FieldSpec("mclk_ratio", "int", "mclk_ratio"),
                FieldSpec("word_bits", "int", "word_bits"),
                FieldSpec("tx_fifo_depth", "int", "tx_fifo_depth"),
                FieldSpec("opt_tone", "bool", "opt_tone"),
                FieldSpec("tone_hz", "int", "tone_hz"),
                FieldSpec("tone_amp", "int", "tone_amp"),
                FieldSpec("auto_start", "bool", "auto_start"),
            ),
        ),
        ExternalKind(
            "uart",
            "serial",
            True,
            _one("uart", 2, "<rx >tx <cts? >rts?"),
            fields=(
                FieldSpec("opt_flow_control", "bool", "opt_flow_control"),
                FieldSpec("baud_freq", "int", "baud_freq"),
                FieldSpec("baud_limit", "int", "baud_limit"),
                FieldSpec("rx_fifo_depth", "int", "rx_fifo_depth"),
                FieldSpec("tx_fifo_depth", "int", "tx_fifo_depth"),
            ),
        ),
        ExternalKind(
            "tv",
            "tv",
            True,
            _one("tv", 4, "<data:8 <clk27 >reset_n"),
            fields=(
                *ints("fb_width fb_height src_width src_height", 1),
                *ints("present_cycles", 1),
                *bools("check_protection"),
            ),
        ),
        ExternalKind(
            "adc",
            "adc",
            True,
            {
                "adc128s022": Variant(
                    "adc128s022",
                    4,
                    _pins(">cs_n >sclk >saddr <sdat"),
                    "clock_hz",
                ),
                "ltc2308": Variant(
                    "ltc2308",
                    4,
                    _pins(">convst >sck >sdi <sdo"),
                    "clock_hz",
                ),
                "max10": Variant(
                    "max10_adc_shell", 5, _pins("<clk10"), "clock_hz"
                ),
            },
            "chip",
            fields=(
                *ints("sclk_hz", 1, ("adc128s022", "ltc2308")),
                FieldSpec(
                    "channel_latency",
                    "int",
                    "channel_latency",
                    limits=Limits(maximum=1),
                    only=("adc128s022", "ltc2308"),
                ),
                *ints(
                    "convst_ns conversion_ns acquisition_ns", 1, ("ltc2308",)
                ),
                *ints("scan_hz", 1, ("max10",)),
            ),
        ),
        ExternalKind(
            "spi",
            "spi",
            True,
            _one("spi", 3, ">sclk >mosi <miso >cs_n:0", "clock_hz"),
            fields=(
                ranged("cs_count", 1, 64),
                ranged("word_width", 1, 32),
                *ints("reset_sclk_hz rx_fifo_depth tx_fifo_depth", 1),
            ),
        ),
        # O invólucro não tem DDC: o I2C do conector é outro kind
        # (`i2c`, numa cópia própria do papel `i2c`). Sem o pino `hpd`
        # o topo amarra `i_hpd` a '0'.
        ExternalKind(
            "hdmi_tmds",
            "hdmi_tmds",
            True,
            _one("hdmi_tmds_tx", 16, ">tmds:3 >clk <hpd?"),
            fields=_VIDEO_FIELDS,
        ),
        ExternalKind(
            "adxl345",
            "adxl345",
            True,
            _one(
                "adxl345",
                3,
                ">cs_n >sclk =mosi <miso? <int1?",
                "clock_hz",
            ),
            fields=(
                *ints("sclk_hz sample_hz cs_high_ns", 1),
                *bools("three_wire"),
            ),
        ),
        # O SPI e a UART do módulo são opcionais: o que a placa não liga
        # fica aberto (saída) ou parado (entrada). O `gpio0` é uma saída
        # com habilitação, sem leitura de volta.
        ExternalKind(
            "wifi",
            "wifi",
            True,
            _one(
                "wifi",
                5,
                ">reset_n =gpio0 <ack >sck? >copi? <cipo? >cs_n? <tx? "
                ">rx? <rts? >cts?",
                "clock_hz",
            ),
            fields=(
                *ints("reset_pulse_ms spi_reset_sclk_hz", 1),
                *ints("spi_rx_fifo_depth spi_tx_fifo_depth", 1),
                *ints("uart_baud_freq uart_baud_limit"),
                *ints("uart_rx_fifo_depth uart_tx_fifo_depth", 1),
                *bools("run_at_reset opt_flow_control"),
            ),
        ),
        # O I2C da câmera é outro kind (`i2c`, na segunda cópia do papel
        # `i2c`), porque a entidade não tem pinos de I2C.
        ExternalKind(
            "mipi",
            "mipi",
            True,
            _one("mipi", 4, "<clk <d:0"),
            fields=(
                ranged("lanes", 1, 4),
                *ints("fb_line_bytes", 4),
                *ints("fb_lines", 1),
                ranged("default_dt", 0, 63),
            ),
        ),
    )
}
# Papéis de pino do `board.yaml` (seção `buses`), na ordem do registro.
BUS_ROLES = tuple(
    dict.fromkeys(k.role for k in EXTERNAL.values() if k.role != "video")
)
KINDS = (*GROUP_KINDS, KIND_TIMER, *EXTERNAL)


def is_group_block(item: dict[str, Any]) -> bool:
    """Diz se um periférico é um bloco de grupos.

    Parameters
    ----------
    item : dict of {str: Any}
        Uma entrada de `peripherals`.

    Returns
    -------
    bool
        True para `gpio` e `seg_display`.
    """
    return item.get("kind") in GROUP_KINDS


def external_of(item: dict[str, Any]) -> ExternalKind | None:
    """Dá o tipo externo de um periférico.

    Parameters
    ----------
    item : dict of {str: Any}
        Uma entrada de `peripherals`.

    Returns
    -------
    ExternalKind or None
        O tipo; None para qualquer outro periférico.
    """
    return EXTERNAL.get(str(item.get("kind")))
