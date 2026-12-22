"""Auxiliares de teste: ELF do Spike, golden e .hex de simulação."""

from dataclasses import replace
from pathlib import Path
from typing import Any

from riscv_tools import (
    bin_to_image,
    golden_generator,
)
from riscv_tools import compiler as compiler_mod
from riscv_tools.cli.discovery import CTest
from riscv_tools.cli.toolchain import (
    build_setup,
    optional_path,
    spike_target,
    syscalls_sources,
)
from riscv_tools.config_schema import (
    Compilers,
    toolchain_of,
    view,
)
from riscv_tools.config_views import (
    DataMemory,
    EmulatorKeys,
    SpikeTools,
)


def spike_elf(
    cfg: dict[str, Any], name: str, build_dir: Path, root: Path, src: Path
) -> Path:
    """Retorna o ELF que o Spike deve rodar num teste.

    O ELF é construído se preciso.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada do projeto.
    name : str
        O nome deste teste. build_dir/{name}.elf já precisa existir (a
        saída de compiler.compile_test), a não ser que
        paths.golden_linker_script esteja configurado, e então um
        build_dir/{name}.golden.elf separado é construído.
    build_dir : Path
        Onde ficam os ELFs.
    root : Path
        O diretório raiz do projeto que consome, que resolve
        paths.boot_memory/golden_linker_script.
    src : Path
        A fonte deste teste, recompilada contra
        paths.golden_linker_script quando configurado.

    Returns
    -------
    Path
        O ELF a entregar ao Spike.
    """
    # Um projeto dividido em BOOT_MEMORY, memória de instruções e de
    # dados (veja riscv_tools.boot_memory) nem sempre pode dar ao Spike
    # o elf_path normal, só da memória de instruções. No hardware real a
    # memória de boot é uma imagem à parte, então esse ELF não tem nada
    # no endereço para onde o programa salta ao terminar
    # (rv32_wait_restart, o código que avisa o HTIF).
    #
    # - emulator.sources é um substituto desse código (e dos símbolos
    #   tohost/fromhost), ligado num ELF feito só para o Spike, com
    #   emulator.gcc_flags. Sem linker script do projeto, quem liga é o
    #   do toolchain (veja toolchain.specs).
    # - paths.golden_linker_script (legado) liga o teste junto com a
    #   fonte da memória de boot (paths.boot_memory) pelo script do
    #   projeto, e o Spike parte da entrada da memória de boot
    #   (emulator.entry_symbol).
    # - Sem nenhum dos dois, reusa build_dir/{name}.elf.
    golden_linker = optional_path(cfg, root, "golden_linker_script")
    boot_memory_src = optional_path(cfg, root, "boot_memory")
    spike_sources = [
        root / s for s in view(cfg, "emulator", EmulatorKeys).sources
    ]
    legacy_combined = golden_linker is not None and boot_memory_src is not None
    if spike_sources or legacy_combined:
        elf_path = build_dir / f"{name}.golden.elf"
        base = build_setup(cfg, root)
        setup = replace(
            base,
            default_timeout_seconds=0.0,
            link=replace(
                base.link,
                linker=golden_linker,
                extra_sources=[
                    *(
                        [boot_memory_src]
                        if legacy_combined and boot_memory_src
                        else []
                    ),
                    *spike_sources,
                    *syscalls_sources(cfg, root),
                ],
                link_flags=list(view(cfg, "emulator", EmulatorKeys).gcc_flags),
            ),
        )
        compiler_mod.compile_test(setup, src, f"{name}.golden", build_dir)
    else:
        elf_path = build_dir / f"{name}.elf"
    return elf_path


def generate_c_golden(
    cfg: dict[str, Any], test: CTest, build_dir: Path, root: Path
) -> Path:
    """Gera o golden.json de um teste .c de memória rodando-o.

    O ELF do teste roda no Spike, de modo que o golden vem sempre do
    modelo de referência e nunca de um valor escrito à mão. O teste
    declara `volatile <type> results[N];` e escreve ali o que quer que
    seja conferido.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada do projeto.
    test : CTest
        O teste. O march dele vai ao Spike como `--isa=`.
        build_dir/{name}.elf precisa existir, a não ser que
        paths.golden_linker_script esteja definido, e então
        build_dir/{name}.golden.elf é construído da fonte contra esse
        script.
    build_dir : Path
        Onde fica {name}.elf e onde {name}.golden.json é escrito.
    root : Path
        O diretório raiz do projeto que consome, que resolve
        paths.boot_memory/golden_linker_script.

    Returns
    -------
    Path
        build_dir/{name}.golden.json.
    """
    name = test.name
    elf_path = spike_elf(cfg, name, build_dir, root, test.src)

    addr_start, addr_end = golden_generator.symbol_range(
        view(cfg, "toolchain", Compilers).nm, elf_path, "results"
    )
    golden = golden_generator.generate_golden(
        spike_target(
            cfg, test.march, view(cfg, "emulator", SpikeTools).entry_symbol
        ),
        elf_path,
        (addr_start, addr_end),
        data_base=view(cfg, "memory", DataMemory).data_base,
        timeout_s=view(cfg, "emulator", SpikeTools).timeout_s,
    )
    golden_path = build_dir / f"{name}.golden.json"
    golden_generator.write_golden_json(golden, golden_path)
    return golden_path


def write_sim_hex(
    cfg: dict[str, Any], stem: Path, bin_: Path, hex_: Path, pad_words: int
) -> None:
    """Escreve o .hex de simulação de um teste.

    O formato é o que sim.hex_format escolhe.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada do projeto.
    stem : Path
        O caminho de construção do teste sem extensão. `<stem>.elf` é o
        ELF usado no formato "verilog".
    bin_ : Path
        O binário plano usado no formato "words".
    hex_ : Path
        Onde escrever o .hex.
    pad_words : int
        Palavras zero no começo do formato "words" (veja
        bin_to_image.read_words). O formato "verilog" leva endereços
        reais no lugar delas.

    Returns
    -------
    None
    """
    if cfg["sim"]["hex_format"] == "verilog":
        compiler_mod.elf_to_verilog_hex(
            toolchain_of(cfg), stem.with_suffix(".elf"), hex_
        )
    else:
        bin_to_image.bin_to_hex(bin_, hex_, pad_words=pad_words)
