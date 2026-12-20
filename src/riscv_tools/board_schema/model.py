"""Os registros tipados em que os arquivos do catálogo são lidos."""

from dataclasses import dataclass, field
from typing import ClassVar

from riscv_tools.board_schema.delegate import Delegate


@dataclass(frozen=True)
class PllSpec:
    """O PLL de uma família de dispositivos.

    Parameters
    ----------
    ip : str
        O IP que faz o PLL (`altera_pll` ou `altpll`).
    vco_mhz : tuple of float
        A menor e a maior frequência do oscilador.
    clock_node_pattern : str
        O nome dos nós internos de clock (para as restrições).
    outputs_max : int
        As saídas que um PLL tem.
    """

    ip: str
    vco_mhz: tuple[float, float]
    clock_node_pattern: str
    outputs_max: int


@dataclass(frozen=True)
class FamilyNames:
    """Os nomes de uma família de dispositivos.

    Parameters
    ----------
    family : str
        O identificador (`cyclone-v`).
    quartus_family : str
        A família como o Quartus a escreve (`Cyclone V`).
    logic_unit : str
        `alm` ou `le`.
    """

    family: str
    quartus_family: str
    logic_unit: str


@dataclass(frozen=True)
class BlockRam:
    """Os blocos de memória de uma família de dispositivos.

    Parameters
    ----------
    kind : str
        O tipo do bloco de memória (`m10k`).
    bits : int
        Os bits de um bloco de memória.
    memory_ip : str
        O IP que infere as memórias.
    """

    kind: str
    bits: int
    memory_ip: str


@dataclass(frozen=True)
class FamilyFeatures:
    """O que uma família de dispositivos tem ou aceita.

    Parameters
    ----------
    virtual_jtag : bool
        Se a família tem o nó Virtual JTAG.
    onchip_flash : str or None
        O IP da FLASH interna, None quando a família não tem uma.
    slew_rate : bool
        Se a família aceita a opção `SLEW_RATE` nos pinos 3.3 V LVTTL (o
        fitter do MAX 10 a recusa).
    qsf : tuple of str
        Atribuições que o `.qsf` de todo projeto da família leva (o MAX
        10 precisa do seu modo de configuração para as memórias com
        conteúdo inicial).
    """

    virtual_jtag: bool
    onchip_flash: str | None
    slew_rate: bool = True
    qsf: tuple[str, ...] = ()


@dataclass(frozen=True)
class Family:
    """O que vale para todo dispositivo de uma família.

    Cada campo dos grupos também é um atributo somente leitura da
    família (`family.logic_unit` lê `family.names.logic_unit`).

    Parameters
    ----------
    names : FamilyNames
        O identificador, o nome no Quartus e a unidade lógica.
    pll : PllSpec
        O PLL da família.
    ram : BlockRam
        Os blocos de memória.
    features : FamilyFeatures
        O que a família tem ou aceita.
    fmax_by_grade : dict of str to float or None
        A frequência de core medida para cada grau de velocidade, em
        MHz; None para um grau que não foi medido.
    calibration : str or None
        O arquivo de calibração, relativo ao catálogo de placas.
    """

    names: FamilyNames
    pll: PllSpec
    ram: BlockRam
    features: FamilyFeatures
    fmax_by_grade: dict[str, float | None]
    calibration: str | None

    family: ClassVar[Delegate[str]] = Delegate("names")
    quartus_family: ClassVar[Delegate[str]] = Delegate("names")
    logic_unit: ClassVar[Delegate[str]] = Delegate("names")
    block_ram_kind: ClassVar[Delegate[str]] = Delegate("ram", "kind")
    block_ram_bits: ClassVar[Delegate[int]] = Delegate("ram", "bits")
    memory_ip: ClassVar[Delegate[str]] = Delegate("ram")
    virtual_jtag: ClassVar[Delegate[bool]] = Delegate("features")
    onchip_flash: ClassVar[Delegate[str | None]] = Delegate("features")
    slew_rate: ClassVar[Delegate[bool]] = Delegate("features")
    qsf: ClassVar[Delegate[tuple[str, ...]]] = Delegate("features")


@dataclass(frozen=True)
class ChipShape:
    """O tamanho e a organização de um chip de memória.

    Parameters
    ----------
    words : int
        As palavras do chip.
    width : int
        Os bits de uma palavra.
    organization : dict of str to int
        Todos os campos da organização (incluídos os bancos e os bits de
        endereço da SDRAM).
    """

    words: int
    width: int
    organization: dict[str, int]


@dataclass(frozen=True)
class ChipTiming:
    """Os tempos e limites de um chip de memória.

    Parameters
    ----------
    timing : dict of str to float
        Os tempos, com os nomes do datasheet.
    io_timing : dict of str to float
        Os tempos de setup, hold e acesso dos pinos.
    max_mhz : float or None
        O teto de clock do grau de velocidade.
    cas_latency : int or None
        A latência CAS da SDRAM.
    tck_cl2_ps : int or None
        O menor período de clock da SDRAM com latência CAS 2; None
        quando o catálogo não o informa.
    """

    timing: dict[str, float]
    io_timing: dict[str, float]
    max_mhz: float | None
    cas_latency: int | None
    tck_cl2_ps: int | None = None


@dataclass(frozen=True)
class ChipSectors:
    """Os setores de apagamento de um chip NOR.

    Parameters
    ----------
    sector_bytes : int or None
        O setor de apagamento da NOR.
    boot_sector_bytes : int or None
        O setor de boot da NOR.
    """

    sector_bytes: int | None
    boot_sector_bytes: int | None


@dataclass(frozen=True)
class Chip:
    """Um chip de memória do catálogo, com o `extends` resolvido.

    Cada campo dos grupos também é um atributo somente leitura do chip
    (`chip.words` lê `chip.shape.words`).

    Parameters
    ----------
    chip : str
        O nome.
    kind : str
        `sdram`, `sram` ou `nor`.
    shape : ChipShape
        As palavras, a largura e a organização.
    timings : ChipTiming
        Os tempos e os limites.
    sectors : ChipSectors
        Os setores de uma NOR.
    source : str
        `datasheet` ou `inferido`.
    """

    chip: str
    kind: str
    shape: ChipShape
    timings: ChipTiming
    sectors: ChipSectors
    source: str

    words: ClassVar[Delegate[int]] = Delegate("shape")
    width: ClassVar[Delegate[int]] = Delegate("shape")
    organization: ClassVar[Delegate[dict[str, int]]] = Delegate("shape")
    timing: ClassVar[Delegate[dict[str, float]]] = Delegate("timings")
    io_timing: ClassVar[Delegate[dict[str, float]]] = Delegate("timings")
    max_mhz: ClassVar[Delegate[float | None]] = Delegate("timings")
    cas_latency: ClassVar[Delegate[int | None]] = Delegate("timings")
    tck_cl2_ps: ClassVar[Delegate[int | None]] = Delegate("timings")
    sector_bytes: ClassVar[Delegate[int | None]] = Delegate("sectors")
    boot_sector_bytes: ClassVar[Delegate[int | None]] = Delegate("sectors")

    @property
    def capacity_bytes(self) -> int:
        """Dá os bytes que um chip guarda.

        Returns
        -------
        int
            As palavras vezes a largura em bytes.
        """
        return self.words * self.width // 8


@dataclass(frozen=True)
class JtagDevice:
    """Um dispositivo da cadeia JTAG.

    Parameters
    ----------
    name : str
        O padrão que o `jtagconfig` imprime para ele.
    idcode : str
        O IDCODE, em hexadecimal.
    fpga : bool
        Se é a FPGA.
    hps : bool
        Se é o hard processor system ARM do dispositivo.
    confirmed : str or None
        Como a entrada foi obtida (`manual`, `repo`, `inferred` ou
        `measured`).
    """

    name: str
    idcode: str
    fpga: bool
    hps: bool = False
    confirmed: str | None = None


@dataclass(frozen=True)
class UsbId:
    """Um identificador USB que distingue o cabo antes de uma cadeia.

    Parameters
    ----------
    usb_id : str
        O par `vid:pid`.
    state : str
        O estado do cabo que ele representa.
    confirmed : str
        Como a entrada foi obtida.
    """

    usb_id: str
    state: str
    confirmed: str


@dataclass(frozen=True)
class Capacity:
    """Uma capacidade do dispositivo, uma quantidade com sua unidade.

    Parameters
    ----------
    kind : str
        A unidade ou o tipo (`alm`, `m10k`, `dsp18x18`); vazio para uma
        contagem simples.
    total : int or None
        Os elementos que o dispositivo tem; None quando não se sabe.
    bits_per_block : int or None
        Os bits de um bloco, para os blocos de memória.
    """

    kind: str
    total: int | None
    bits_per_block: int | None = None


@dataclass(frozen=True)
class IoRole:
    """Um papel das entradas e saídas da placa.

    Parameters
    ----------
    signals : str
        O grupo do arquivo de pinos (`LEDR[9:0]`); o primeiro grupo
        quando o papel tem vários.
    active : str
        `high` ou `low`. Os papéis de uso geral (`gpio`, `ex_io`,
        `hsmc`, `clock_extra`) não têm polaridade e dizem `high`.
    groups : tuple of str
        Todos os grupos do papel, na ordem em que os pinos do papel são
        numerados; vazio quer dizer só `signals`.
    bidirectional : bool
        Os pinos são bidirecionais, então o top faz portas `inout`.
    """

    signals: str
    active: str
    groups: tuple[str, ...] = ()
    bidirectional: bool = False

    @property
    def all_groups(self) -> tuple[str, ...]:
        """Lista os grupos do papel.

        Returns
        -------
        tuple of str
            `groups`, ou só `signals` quando há um grupo.
        """
        return self.groups or (self.signals,)


@dataclass(frozen=True)
class VideoRole:
    """A saída de vídeo da placa, de `io.video`.

    Parameters
    ----------
    kind : str
        `vga` ou `hdmi`.
    channel_bits : int
        Os bits de cada canal de cor que a placa liga (4 ou 8).
    signals : str
        O prefixo dos sinais de vídeo no arquivo de pinos (`VGA`).
    default_mode : str
        O modo usado quando a plataforma não pede nenhum.
    modes : tuple of str
        Os modos que o manual da placa especifica.
    """

    kind: str
    channel_bits: int
    signals: str
    default_mode: str
    modes: tuple[str, ...]


@dataclass(frozen=True)
class VideoAxis:
    """A temporização de um eixo de um modo, em pixels ou linhas.

    Parameters
    ----------
    visible : int
        Os pixels visíveis (colunas ou linhas).
    front_porch : int
        O apagamento antes do sincronismo.
    sync : int
        A largura do sincronismo.
    back_porch : int
        O apagamento depois do sincronismo.
    total : int
        O período inteiro.
    positive : bool
        Se o pulso de sincronismo é alto (`polarity: positive`).
    """

    visible: int
    front_porch: int
    sync: int
    back_porch: int
    total: int
    positive: bool


@dataclass(frozen=True)
class VideoMode:
    """Uma entrada do catálogo de modos de vídeo.

    Parameters
    ----------
    name : str
        O identificador, `<width>x<height>@<hertz>`.
    pixel_clock_mhz : float
        O clock de pixel.
    horizontal : VideoAxis
        A temporização de uma linha.
    vertical : VideoAxis
        A temporização de um quadro.
    """

    name: str
    pixel_clock_mhz: float
    horizontal: VideoAxis
    vertical: VideoAxis

    @property
    def width(self) -> int:
        """Dá as colunas visíveis."""
        return self.horizontal.visible

    @property
    def height(self) -> int:
        """Dá as linhas visíveis."""
        return self.vertical.visible

    @property
    def refresh_hz(self) -> int:
        """Dá a taxa de atualização escrita no nome."""
        return int(self.name.rsplit("@", 1)[1])


@dataclass(frozen=True)
class MemoryDevice:
    """Uma memória da placa, no formato que cada tipo precisa.

    Parameters
    ----------
    chip : str or None
        O chip do catálogo; None para uma memória dentro da FPGA.
    chips : int
        Os chips em paralelo (a SDRAM); 1 para as demais.
    bus_width : int or None
        A largura ligada, para a SRAM e a NOR.
    signals : tuple of str
        Os prefixos dos sinais no arquivo de pinos.
    clk_phase_ps : int or None
        A fase do clock que sai para a SDRAM.
    bytes : int or None
        Os bytes, para as memórias sem chip do catálogo.
    """

    chip: str | None = None
    chips: int = 1
    bus_width: int | None = None
    signals: tuple[str, ...] = ()
    clk_phase_ps: int | None = None
    bytes: int | None = None


@dataclass(frozen=True)
class ClockInput:
    """Um clock que entra na placa.

    Parameters
    ----------
    name : str
        O nome que o resto do arquivo usa.
    signal : str
        O sinal do arquivo de pinos.
    mhz : float
        A frequência.
    """

    name: str
    signal: str
    mhz: float


@dataclass(frozen=True)
class Jtag:
    """O lado JTAG de uma placa.

    Parameters
    ----------
    cable : str
        O tipo de cabo.
    cable_name : str or None
        O nome que o `jtagconfig` dá ao cabo.
    chain : tuple of JtagDevice
        Os dispositivos esperados na cadeia, em ordem.
    usb : tuple of UsbId
        Os identificadores USB do cabo.
    """

    cable: str
    cable_name: str | None
    chain: tuple[JtagDevice, ...]
    usb: tuple[UsbId, ...]


@dataclass(frozen=True)
class Resources:
    """O que o dispositivo tem, de `resources`.

    Parameters
    ----------
    logic : Capacity
        A lógica do dispositivo.
    block_ram : Capacity
        Os blocos de memória.
    multipliers : Capacity
        Os elementos multiplicadores.
    plls : int or None
        Os PLLs.
    user_pins : int or None
        Os pinos de usuário do encapsulamento.
    """

    logic: Capacity
    block_ram: Capacity
    multipliers: Capacity
    plls: int | None
    user_pins: int | None


@dataclass(frozen=True)
class Clocks:
    """Os clocks e o reset de uma placa.

    Parameters
    ----------
    inputs : tuple of ClockInput
        Os clocks que entram.
    reference : str
        A entrada que alimenta o PLL.
    reset_signal : str
        O sinal de reset do usuário.
    reset_active : str
        `high` ou `low`.
    """

    inputs: tuple[ClockInput, ...]
    reference: str
    reset_signal: str
    reset_active: str


@dataclass(frozen=True)
class Console:
    """O console de uma placa.

    Parameters
    ----------
    default : str
        O console padrão, `jtag`.
    uart : tuple of str
        Os sinais de recepção e transmissão da UART, vazio sem uma.
    """

    default: str
    uart: tuple[str, ...]


@dataclass(frozen=True)
class BusInstance:
    """Uma cópia de um papel dos pinos de um periférico externo.

    Parameters
    ----------
    pins : tuple of tuple of (str, str)
        Os pinos do papel como `(name, signal)`, na ordem do papel no
        `board.yaml`. O sinal é um nome de pino do arquivo de pinos ou
        um barramento (`SD_DAT[3:0]`).
    chip : str
        O chip que a cópia liga, num papel que tem vários (`adc`); vazio
        nos demais.
    """

    pins: tuple[tuple[str, str], ...]
    chip: str = ""

    def signal(self, name: str) -> str | None:
        """Acha o sinal de um pino do papel.

        Parameters
        ----------
        name : str
            O pino do papel (`clk`).

        Returns
        -------
        str or None
            O sinal, None quando a cópia não liga o pino.
        """
        return dict(self.pins).get(name)


@dataclass(frozen=True)
class BoardIdentity:
    """Quem é uma placa.

    Parameters
    ----------
    board : str
        O identificador.
    name : str
        O nome comercial.
    family : str
        O arquivo de família.
    device : str
        O nome completo do dispositivo.
    speed_grade : str
        O grau de velocidade.
    target_level : str or None
        O nível de suporte pretendido, `N0` a `N4`.
    """

    board: str
    name: str
    family: str
    device: str
    speed_grade: str
    target_level: str | None


@dataclass(frozen=True)
class BoardIo:
    """As entradas, saídas e memórias que uma placa oferece.

    Parameters
    ----------
    io : dict of str to IoRole
        Os papéis de entradas e saídas, exceto o vídeo.
    memories : dict of str to MemoryDevice
        As memórias, com as chaves `sdram`, `sram`, `nor`,
        `onchip_flash`, `serial_flash`.
    console : Console
        O console padrão e a UART.
    video : VideoRole or None
        A saída de vídeo; None quando a placa não tem.
    buses : dict of str to tuple of BusInstance
        Os pinos de cada papel dos periféricos externos (`ps2`, `sd`,
        `i2c` e assim por diante), uma instância para cada cópia da
        placa.
    connectors : dict of str to tuple of str
        Para cada conector de depuração (`MIPI20`, `MICTOR38`), um grupo
        de sinais por header que aceita o adaptador.
    """

    io: dict[str, IoRole]
    memories: dict[str, MemoryDevice]
    console: Console
    video: VideoRole | None = None
    buses: dict[str, tuple[BusInstance, ...]] = field(
        default_factory=dict[str, tuple[BusInstance, ...]]
    )
    connectors: dict[str, tuple[str, ...]] = field(
        default_factory=dict[str, tuple[str, ...]]
    )


@dataclass(frozen=True)
class BoardFiles:
    """O arquivo de pinos de uma placa e as notas sobre ela.

    Parameters
    ----------
    pins : str
        O arquivo de pinos, relativo à pasta da placa.
    notes : tuple of str
        As armadilhas da placa.
    """

    pins: str = "pins.yaml"
    notes: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class Board:
    """O que uma placa oferece, segundo o seu `board.yaml`.

    Cada campo dos grupos também é um atributo somente leitura da placa
    (`board.device` lê `board.identity.device`).

    Parameters
    ----------
    identity : BoardIdentity
        Quem é a placa (identificador, nome, família, dispositivo, grau
        de velocidade e nível de suporte).
    jtag : Jtag
        O cabo e a cadeia.
    resources : Resources
        As capacidades do dispositivo.
    clocks : Clocks
        Os clocks e o reset.
    offers : BoardIo
        Os papéis de entradas e saídas, as memórias, o console, o vídeo
        e os barramentos.
    files : BoardFiles
        O arquivo de pinos e as notas.
    """

    identity: BoardIdentity
    jtag: Jtag
    resources: Resources
    clocks: Clocks
    offers: BoardIo
    files: BoardFiles = field(default_factory=BoardFiles)

    board: ClassVar[Delegate[str]] = Delegate("identity")
    name: ClassVar[Delegate[str]] = Delegate("identity")
    family: ClassVar[Delegate[str]] = Delegate("identity")
    device: ClassVar[Delegate[str]] = Delegate("identity")
    speed_grade: ClassVar[Delegate[str]] = Delegate("identity")
    target_level: ClassVar[Delegate[str | None]] = Delegate("identity")
    io: ClassVar[Delegate[dict[str, IoRole]]] = Delegate("offers")
    memories: ClassVar[Delegate[dict[str, MemoryDevice]]] = Delegate("offers")
    console: ClassVar[Delegate[Console]] = Delegate("offers")
    video: ClassVar[Delegate[VideoRole | None]] = Delegate("offers")
    buses: ClassVar[Delegate[dict[str, tuple[BusInstance, ...]]]] = Delegate(
        "offers"
    )
    connectors: ClassVar[Delegate[dict[str, tuple[str, ...]]]] = Delegate(
        "offers"
    )
    pins: ClassVar[Delegate[str]] = Delegate("files")
    notes: ClassVar[Delegate[tuple[str, ...]]] = Delegate("files")


@dataclass(frozen=True)
class Pin:
    """Um sinal de um arquivo de pinos.

    Parameters
    ----------
    name : str
        O sinal, com o índice entre colchetes num barramento.
    pin : str
        O pino do dispositivo.
    io_standard : str
        O padrão de E/S do Quartus.
    direction : str
        `in`, `out` ou `inout`.
    confirmed : str
        `manual`, `repo` ou `inferred`.
    """

    name: str
    pin: str
    io_standard: str
    direction: str
    confirmed: str
