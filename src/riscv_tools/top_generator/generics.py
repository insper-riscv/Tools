"""Escreve os generics do SoC no topo da placa."""

from typing import Any, cast

from riscv_tools.board_clocks import ClockPlan
from riscv_tools.interrupt_map.irq_lines import IRQ_GENERICS, listed_lines
from riscv_tools.interrupt_map.timers import soc_timer
from riscv_tools.mapping_access import subdict
from riscv_tools.memory_choice import memory as memory_choice
from riscv_tools.memory_map.parts import direct_window
from riscv_tools.rtl_names import RtlNames
from riscv_tools.top_generator.spec import (
    TopSpec,
    builtin_index,
    console,
    external,
    flash_ctrl_index,
    mapped_ports,
    soc_role_ports,
)

_NO_INTERRUPTS = {
    "clint_tick_cycles": "1",
    "plic_n_sources": "6",
    "plic_priority_bits": "3",
    "plic_addr_width": "20",
}
# O SoC exige `plic_n_sources` de 6 a 1023, e o pacote do mapa traz o
# maior identificador de fonte, que numa plataforma com poucas linhas é
# menor que 6; o `max_of` do pacote do interconector aplica o piso (o
# Quartus Lite não tem a função `maximum`).
_PLIC_FROM_PACKAGE = {
    "clint_tick_cycles": "CLINT_TICK_CYCLES",
    "plic_n_sources": "work.interconnect_pkg.max_of(6, (0 => PLIC_N_SOURCES))",
    "plic_priority_bits": "PLIC_PRIORITY_BITS",
    "plic_addr_width": "PLIC_ADDR_WIDTH",
}


def _interrupt_generics(spec: TopSpec) -> list[str]:
    """Escreve os generics de interrupção do SoC.

    Os valores vêm do pacote do mapa quando a plataforma tem PLIC e são
    os padrões do SoC caso contrário, de modo que as constantes
    `PLIC_*` e `CLINT_*` nunca são lidas de um pacote que não as tem.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    list of str
        As associações de generic.
    """
    section = subdict(spec.platform, "interrupts")
    wired = "sources" in section or "plic" in section
    values = _PLIC_FROM_PACKAGE if wired else _NO_INTERRUPTS
    return [f"{name} => {value}" for name, value in values.items()]


def soc_generics(spec: TopSpec) -> list[str]:
    """Monta os generics do SoC de um topo de placa.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    list of str
        As associações de generic.
    """
    written = core_generics(spec) + _role_generics(spec)
    return written + irq_generics(spec, spec.rtl)


def irq_generics(spec: TopSpec, rtl: RtlNames) -> list[str]:
    """Monta os generics das linhas do PLIC.

    Parameters
    ----------
    spec : TopSpec
        O topo.
    rtl : RtlNames
        Os nomes das entidades do projeto.

    Returns
    -------
    list of str
        `<nome>_irq_id => IRQ_<NOME>` de cada fonte que a plataforma
        lista e cujo generic o SoC do projeto declara; um SoC anterior
        tem a linha fixa e não recebe nada.
    """
    lines = listed_lines(spec.platform)
    if not lines:
        return []
    declared = rtl.generics("soc")
    return [
        f"{name} => IRQ_{IRQ_GENERICS[name]}"
        for name in lines
        if name in declared
    ]


def core_generics(spec: TopSpec) -> list[str]:
    """Monta os generics do SoC que não dependem dos pinos.

    As extensões de ISA não são generics do SoC; ele as lê do
    `config_pkg` da plataforma.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    list of str
        As associações de generic.
    """
    regions = external(spec)
    # Com a primeira memória de instruções dentro do núcleo, a
    # BOOT_MEMORY do SoC é a janela direta.
    direct = direct_window(spec.platform) is not None
    boot = "DIRECT_MEMORY" if direct else "BOOT_MEMORY"
    generics = [
        f"boot_memory_size_bytes => {boot}_SIZE_BYTES",
        "instr_end_kib => INSTR_END_KIB",
        "data_base_kib => DATA_BASE_KIB",
        "data_end_kib => DATA_END_KIB",
        f"instr_on_bus => {str('instr' in regions).lower()}",
        f"data_on_bus => {str('data' in regions).lower()}",
        "mem_l1i => MEM_L1I",
        "mem_l1i_size_bits => MEM_L1I_SIZE_BITS",
        "mem_l1d_size_bits => MEM_L1D_SIZE_BITS",
        "cache_window_bits => MEM_L1I_WINDOW_BITS",
        *_interrupt_generics(spec),
        *_table_generics(),
        *_index_generics(spec, (("clint", "CLINT"), ("plic", "PLIC"))),
        *timer_generics(spec),
        *trace_generics(spec),
    ]
    generics += _dcache_generics(spec)
    if "zihpm" in str(spec.platform.get("profile", "")).lower():
        generics += ["hpm_counters => HPM_COUNTERS", "hpm_width => HPM_WIDTH"]
    return generics + _timing_generics(spec)


def _dcache_generics(spec: TopSpec) -> list[str]:
    """Monta os generics da fila e da memória interna da dcache.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    list of str
        As associações de generic; vazia sem fila nem memória interna.
    """
    memory = subdict(spec.platform, "memory")
    entry = memory.get("dcache")
    dcache = cast(dict[str, Any], entry) if isinstance(entry, dict) else {}
    generics: list[str] = []
    depth = int(dcache.get("write_buffer", 0))
    if depth:
        generics.append(f"mem_l1d_write_buffer => {depth}")
    kib = int(dcache.get("scratch_kib", 0))
    if kib:
        base = int(dcache.get("scratch_base", 0)) // 1024
        generics += [
            f"mem_l1d_scratch_kib => {kib}",
            f"mem_l1d_scratch_base_kib => {base}",
        ]
    return generics


def timer_generics(spec: TopSpec) -> list[str]:
    """Monta os generics dos temporizadores de uso geral.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    list of str
        As tabelas `TIMER_INDICES` e `TIMER_IRQ_IDS` do pacote do mapa,
        uma instância do temporizador por linha delas; nada quando a
        plataforma não tem temporizador.
    """
    if not soc_timer(spec.platform):
        return []
    return [
        "timer_indices => TIMER_INDICES",
        "timer_irq_ids => TIMER_IRQ_IDS",
    ]


# O generic do índice e o nome da janela de cada componente de trace.
_TRACE_WINDOWS = (
    ("trace_te", "TRACE_ENCODER"),
    ("trace_ram", "TRACE_RAM"),
    ("trace_funnel", "TRACE_FUNNEL"),
    ("trace_pib", "TRACE_PIB"),
    ("trace_atb", "TRACE_ATB"),
)


def trace_generics(spec: TopSpec) -> list[str]:
    """Monta os generics das janelas de trace.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    list of str
        `trace_*_index => TRACE_*_INDEX` de cada janela listada, e
        `soc_trace_funnel` com o funil; vazia sem trace.
    """
    out = _index_generics(spec, _TRACE_WINDOWS)
    if builtin_index(spec.platform, "TRACE_FUNNEL") is not None:
        out.append("soc_trace_funnel => true")
    return out


def fetch_aligned(plan: ClockPlan) -> bool:
    """Diz se o relógio de busca é o do núcleo (mesma freq. e fase).

    Parameters
    ----------
    plan : ClockPlan
        Os relógios da geração.

    Returns
    -------
    bool
        Verdadeiro quando existe `fetch` com a frequência e a fase de
        `core`: as memórias de instrução leem, na borda do núcleo, o
        endereço do PC do ciclo seguinte (`early_fetch_addr`), e o laço
        do PC até a cache de instruções não depende de fase.
    """
    fetch = plan.get("fetch")
    core = plan.get("core")
    return (
        fetch is not None
        and core is not None
        and fetch.mhz == core.mhz
        and fetch.phase_ps == core.phase_ps
    )


def _timing_generics(spec: TopSpec) -> list[str]:
    """Monta os generics do SoC que cortam caminho crítico da placa.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    list of str
        As linhas: interrupções registradas, seleção rápida da cache de
        instruções (com o relógio de busca defasado do núcleo, ou com o
        endereço do PC do ciclo seguinte quando o de busca tem a fase do
        núcleo), página da memória de dados fora da cache de dados,
        falhas de acesso com as janelas válidas do mapa e controlador de
        FLASH. Os generics de uma cache só saem quando ela existe,
        porque o SoC os recusa sem ela.
    """
    staggered = spec.plan.get("fetch") is not None
    aligned = fetch_aligned(spec.plan)
    # Sem a seção `memory` não há escolha de cache a respeitar.
    caches = memory_choice.read(spec.platform)[0]
    icache = caches is None or caches.mem_l1i
    dcache = caches is None or caches.mem_l1d
    out = [
        "registered_irqs => true",
        "strict_periph => STRICT_PERIPH",
    ]
    if staggered and icache:
        out.append("fast_mem_l1i_select => true")
    if aligned:
        out.append("early_fetch_addr => true")
    if "data" in external(spec) and dcache:
        out += [
            "mem_l1d_bypass => true",
            "mem_l1d_bypass_page => DATA_LAST_PAGE",
        ]
    ctrl = flash_ctrl_index(spec)
    if ctrl is not None:
        out += [
            "soc_flash_ctrl => true",
            "flash_ctrl_index => FLASH_CTRL_INDEX",
        ]
    return out


def _table_generics() -> list[str]:
    """Monta os generics com as tabelas de janelas do pacote do mapa.

    Returns
    -------
    list of str
        A quantidade de periféricos e as tabelas de bases e de máscaras,
        que o interconector usa para decodificar cada periférico; as
        tabelas passam por conversão porque o pacote do mapa declara o
        próprio tipo de vetor de endereços, e o SoC espera outro.
    """
    cast_to = "work.interconnect_pkg.addr_array_t"
    return [
        "periph_count => PERIPH_COUNT",
        f"periph_bases => {cast_to}(PERIPH_BASES)",
        f"periph_masks => {cast_to}(PERIPH_MASKS)",
    ]


def _index_generics(
    spec: TopSpec, names: tuple[tuple[str, str], ...]
) -> list[str]:
    """Monta os generics de índice dos periféricos da plataforma.

    Parameters
    ----------
    spec : TopSpec
        O topo.
    names : tuple of tuple of (str, str)
        O prefixo do generic e o nome do periférico em `peripherals`.

    Returns
    -------
    list of str
        `<prefixo>_index => <NOME>_INDEX` de cada periférico listado; o
        índice vem do pacote do mapa, nunca de um número fixo no topo.
    """
    return [
        f"{prefix}_index => {name}_INDEX"
        for prefix, name in names
        if builtin_index(spec.platform, name) is not None
    ]


def _role_generics(spec: TopSpec) -> list[str]:
    """Monta os generics dos papéis de E/S e do console.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    list of str
        As associações de generic, com largura e polaridade por papel;
        chaves e botões só são ligados quando o `platform.yaml` os
        mapeia como periférico, pois sem janela o SoC rejeita o índice.
    """
    out: list[str] = []
    for role in ("switches", "keys"):
        ports = mapped_ports(spec, role)
        out.append(f"soc_{role} => {str(bool(ports)).lower()}")
        # Os pinos são ligados à porta do SoC mesmo sem o papel, então a
        # largura vai sempre: o padrão dele é o da DE0-CV.
        pins = soc_role_ports(spec, role)
        if pins:
            out.append(f"{role}_width => {pins[0].width}")
        if ports:
            low = str(ports[0].active == "low").lower()
            out.append(f"{role}_active_low => {low}")
    digits = mapped_ports(spec, "display")
    out += [
        f"soc_display => {str(bool(digits)).lower()}",
    ]
    if digits:
        out += [
            f"display_digits => {len(digits)}",
            f"display_active_low => {str(digits[0].active == 'low').lower()}",
        ]
    jtag = console(spec) == "jtag"
    out += [
        f"soc_uart_jtag => {str(jtag).lower()}",
        f"soc_uart_pins => {str(not jtag).lower()}",
    ]
    return out + _index_generics(
        spec,
        (
            ("switches", "SWITCHES"),
            ("keys", "KEYS"),
            ("display", "DISPLAY"),
            ("uart_jtag", "UART"),
            ("uart_pins", "UART"),
        ),
    )


def video_generics(spec: TopSpec) -> list[str]:
    """Escreve os generics do vídeo resolvido.

    Os generics ficam disponíveis para a instância do periférico de
    vídeo; o topo ainda não a instancia, de modo que o mapa de generics
    do SoC não os recebe.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    list of str
        As associações de generic; vazia quando a plataforma não pede
        vídeo.
    """
    return [] if spec.video is None else spec.video.generics()
