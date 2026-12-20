"""Testes do vhdl_style: o VSG com as regras locais do projeto."""

import argparse
from pathlib import Path

import pytest
from support import check, check_equal, check_false, check_in

from riscv_tools import cli
from riscv_tools.cli.vhdl_style_cmd import (
    cmd_check_vhdl_style,
    cmd_vhdl_files,
    cmd_vsg_config,
    cmd_vsg_rules,
)
from riscv_tools.vhdl_style import (
    BOARD_CONFIG,
    CONFIG,
    LOCAL_RULES,
    check_vhdl_style,
    vhdl_files,
)

BAR = "-- " + "=" * 77

HEADER = f"""{BAR}
-- Multiplexador de duas entradas
--
-- Seleciona i_d0 ou i_d1 conforme i_sel.
{BAR}
"""

GOOD = (
    HEADER
    + """
library ieee;
use ieee.std_logic_1164.all;

entity mux_2x1 is
    generic (
        -- Largura em bits dos barramentos
        DATA_WIDTH : natural := 32
    );
    port (
        -- Entrada selecionada quando i_sel vale '0'
        i_d0  : in    std_logic_vector(DATA_WIDTH - 1 downto 0);
        -- Bit seletor
        i_sel : in    std_logic;
        -- Saída multiplexada
        o_out : out   std_logic_vector(DATA_WIDTH - 1 downto 0)
    );
end entity mux_2x1;

architecture rtl of mux_2x1 is

    -- Constante de teste
    constant WIDTH_MAX : natural := 64;

    -- Tipo de teste
    type state_t is (S_A, S_B);

    -- Sinal interno
    signal sel : std_logic;

begin

    -- A palavra component aparece só neste comentário.
    inst_sub : entity work.other
        port map (
            i_a => i_d0,
            o_b => o_out
        );

end architecture rtl;
"""
)

# Os sinais do `sram_ctrl_tb.vhd` do Memory, como o `vsg --fix` os deixa
# (uma declaração por linha, e só a primeira com o comentário).
FIXED_SIGNALS = """
architecture tb of sram_ctrl_tb is

    -- Pinos de controle.
    signal ce_n : std_logic;
    signal oe_n : std_logic;
    signal we_n : std_logic;
    signal lb_n : std_logic;
    signal ub_n : std_logic;

begin
end architecture tb;
"""

# Os mesmos sinais antes da correção, um comentário para os cinco nomes.
ORIGINAL_SIGNALS = """
architecture tb of sram_ctrl_tb is

    -- Pinos de controle.
    signal ce_n, oe_n, we_n, lb_n, ub_n : std_logic;

begin
end architecture tb;
"""

# Os sinais do `soc.vhd` do Insper-RISC-V depois da mesma correção.
FIXED_IRQ_SIGNALS = """
architecture rtl of soc is

    -- Interrupção de software de máquina (MSIP), saída do CLINT.
    signal irq_software   : std_logic := '0';
    -- As três linhas de interrupção como o núcleo as recebe.
    signal irq_timer_q    : std_logic := '0';
    signal irq_software_q : std_logic := '0';
    signal irq_external_q : std_logic := '0';
    -- Interrupção externa de máquina (MEIP), saída do PLIC.
    signal irq_external   : std_logic := '0';

begin
end architecture rtl;
"""

ENTITY = """
library ieee;
use ieee.std_logic_1164.all;

entity e is
end entity e;
"""


def _write(root: Path, name: str, text: str) -> None:
    """Cria um arquivo VHDL abaixo da raiz."""
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _violations(tmp_path: Path, text: str) -> list[str]:
    """Roda o portão sobre um único fonte."""
    _write(tmp_path, "src/x.vhd", text)
    return check_vhdl_style(tmp_path)


def _lines_of(problems: list[str], rule: str) -> list[int]:
    """Lista as linhas em que uma regra acusa, na saída syntastic."""
    return [
        int(problem.split("(")[1].split(")")[0])
        for problem in problems
        if f"){rule} -- " in problem
    ]


def _rule_lines(tmp_path: Path, text: str, rule: str) -> list[int]:
    """Roda o portão num fonte e lista onde uma regra acusa."""
    return _lines_of(_violations(tmp_path, text), rule)


def _line_of(text: str, needle: str) -> int:
    """Acha o número, a partir de 1, da primeira linha com o texto."""
    for number, line in enumerate(text.splitlines(), start=1):
        if needle in line:
            return number
    raise AssertionError(needle)


def test_a_conforming_file_has_no_violation(tmp_path: Path) -> None:
    """Um arquivo que segue o guia passa em todas as regras."""
    check_false(_violations(tmp_path, GOOD))


def test_header_is_required(tmp_path: Path) -> None:
    """Arquivo sem o bloco de cabeçalho é acusado na linha 1."""
    problems = _violations(tmp_path, GOOD.removeprefix(HEADER))
    check_equal(_lines_of(problems, "header_900"), [1])
    check_in("cabeçalho", problems[0])


def test_header_needs_description_and_closing_line(tmp_path: Path) -> None:
    """Cabeçalho sem texto ou sem a barra final falha."""
    body = GOOD.removeprefix(HEADER)
    check_equal(
        _rule_lines(tmp_path, f"{BAR}\n{BAR}\n{body}", "header_900"),
        [1],
    )
    check_equal(
        _rule_lines(tmp_path, f"{BAR}\n-- texto\n{body}", "header_900"),
        [1],
    )


def test_header_has_no_minimum_width(tmp_path: Path) -> None:
    """Um cabeçalho de 40 colunas passa, e um de 100 também."""
    body = GOOD.removeprefix(HEADER)
    for width in (40, 100):
        line = "-- " + "=" * (width - 3)
        problems = _violations(tmp_path, f"{line}\n-- texto\n{line}\n{body}")
        check_equal(_lines_of(problems, "header_900"), [])


def test_libraries_allow_only_the_two_packages(tmp_path: Path) -> None:
    """Outro pacote da IEEE falha, e o `numeric_std` passa."""
    text = GOOD.replace(
        "use ieee.std_logic_1164.all;",
        "use ieee.std_logic_1164.all;\nuse ieee.numeric_std.all;",
    )
    check_equal(_rule_lines(tmp_path, text, "library_900"), [])
    text = GOOD.replace(
        "use ieee.std_logic_1164.all;",
        "use ieee.std_logic_1164.all;\nuse ieee.std_logic_arith.all;",
    )
    problems = _violations(tmp_path, text)
    check_equal(
        _lines_of(problems, "library_900"),
        [_line_of(text, "std_logic_arith")],
    )
    check_in("ieee.std_logic_arith", problems[0])


def test_component_is_forbidden_but_not_in_comments(tmp_path: Path) -> None:
    """Declarar component falha. A palavra num comentário não."""
    check_equal(_rule_lines(tmp_path, GOOD, "component_900"), [])
    text = GOOD.replace(
        "    -- Sinal interno\n",
        "    component other is\n    end component other;\n"
        "    -- Sinal interno\n",
    )
    check_equal(
        _rule_lines(tmp_path, text, "component_900"),
        [_line_of(text, "component other")],
    )


def test_component_has_no_exception_for_generated_wrappers(
    tmp_path: Path,
) -> None:
    """O wrapper de um PLL é acusado como qualquer arquivo."""
    text = GOOD.replace(
        "    -- Sinal interno\n",
        "    component pll_0002 is\n    end component pll_0002;\n"
        "    -- Sinal interno\n",
    )
    _write(tmp_path, "src/pll/pll.vhd", text)
    problems = check_vhdl_style(tmp_path)
    check_equal(
        _lines_of(problems, "component_900"),
        [_line_of(text, "component pll_0002")],
    )
    check_in("src/pll/pll.vhd", problems[0])


def test_component_instance_is_forbidden(tmp_path: Path) -> None:
    """A instância `inst_x : component x` também falha."""
    text = GOOD.replace(
        "inst_sub : entity work.other", "inst_sub : component other"
    )
    check_equal(
        _rule_lines(tmp_path, text, "component_900"),
        [_line_of(text, "component other")],
    )


def test_port_map_must_associate_by_name(tmp_path: Path) -> None:
    """Cada associação posicional de um `port map` falha."""
    text = GOOD.replace("i_a => i_d0,", "i_d0,")
    check_equal(
        _rule_lines(tmp_path, text, "port_map_900"),
        [_line_of(text, "i_d0,")],
    )
    text = GOOD.replace(
        "i_a => i_d0,\n            o_b => o_out", "i_d0, o_out"
    )
    line = _line_of(text, "i_d0, o_out")
    check_equal(_rule_lines(tmp_path, text, "port_map_900"), [line, line])


def test_docstrings_are_needed_above_each_declaration(
    tmp_path: Path,
) -> None:
    """Falta de comentário, comentário no fim e separador falham."""
    text = GOOD.replace("    -- Sinal interno\n", "")
    check_equal(
        _rule_lines(tmp_path, text, "docstring_900"),
        [_line_of(text, "signal sel")],
    )
    text = GOOD.replace(
        "    -- Sinal interno\n    signal sel : std_logic;",
        "    signal sel : std_logic; -- Sinal interno",
    )
    check_equal(
        _rule_lines(tmp_path, text, "docstring_900"),
        [_line_of(text, "signal sel")],
    )
    text = GOOD.replace("    -- Sinal interno\n", f"    {BAR}\n")
    check_equal(
        _rule_lines(tmp_path, text, "docstring_900"),
        [_line_of(text, "signal sel")],
    )


def test_docstrings_cover_generics_and_ports(tmp_path: Path) -> None:
    """Cada generic e porta precisa do próprio comentário."""
    text = GOOD.replace("        -- Largura em bits dos barramentos\n", "")
    check_equal(
        _rule_lines(tmp_path, text, "docstring_900"),
        [_line_of(text, "DATA_WIDTH :")],
    )
    text = GOOD.replace("        -- Bit seletor\n", "")
    check_equal(
        _rule_lines(tmp_path, text, "docstring_900"),
        [_line_of(text, "i_sel :")],
    )


def test_docstrings_skip_subprogram_parameters(tmp_path: Path) -> None:
    """Os parâmetros de uma função não são declarações."""
    text = GOOD.replace(
        "    -- Sinal interno\n",
        "    -- Soma um\n    function inc(x : natural) return natural is\n"
        "    begin\n        return x + 1;\n    end function inc;\n"
        "    -- Sinal interno\n",
    )
    check_equal(_rule_lines(tmp_path, text, "docstring_900"), [])


def test_real_memory_signals_before_the_fix_pass(tmp_path: Path) -> None:
    """Um comentário para cinco nomes é uma só declaração."""
    problems = _violations(tmp_path, HEADER + ENTITY + ORIGINAL_SIGNALS)
    check_equal(_lines_of(problems, "docstring_900"), [])


def test_real_memory_signals_after_the_fix_fail(tmp_path: Path) -> None:
    """Os quatro nomes que a correção separou perdem o comentário."""
    problems = _violations(tmp_path, HEADER + ENTITY + FIXED_SIGNALS)
    lines = _lines_of(problems, "docstring_900")
    check_equal(len(lines), 4)
    check_equal(lines, list(range(lines[0], lines[0] + 4)))
    check_in("signal", problems[0])


def test_real_insper_signals_after_the_fix_fail(tmp_path: Path) -> None:
    """Três sinais do SoC perdem o comentário e dois o mantêm."""
    problems = _violations(tmp_path, HEADER + ENTITY + FIXED_IRQ_SIGNALS)
    check_equal(len(_lines_of(problems, "docstring_900")), 2)


def test_ports_and_names_come_from_the_vsg_rules(tmp_path: Path) -> None:
    """Prefixos, constantes, tipos e rótulos usam as regras do VSG."""
    text = GOOD.replace("i_sel", "sel_i").replace("WIDTH_MAX", "width_max")
    text = text.replace("state_t", "state").replace("inst_sub", "sub")
    problems = _violations(tmp_path, text)
    for rule in ("port_600", "constant_004", "type_600", "instantiation_601"):
        check(_lines_of(problems, rule), rule)


def test_vendor_code_is_left_out(tmp_path: Path) -> None:
    """Os arquivos de `vendor/` não são listados."""
    _write(tmp_path, "src/uart/vendor/x.vhd", "entity x is end;\n")
    _write(tmp_path, "src/a.vhd", GOOD)
    check_equal(vhdl_files(tmp_path), ["src/a.vhd"])


def test_quartus_megafunction_files_are_listed(tmp_path: Path) -> None:
    """Um arquivo que usa `altera_mf` é listado como os outros."""
    _write(tmp_path, "src/a.vhd", GOOD)
    _write(tmp_path, "src/b.vhd", "library altera_mf;\n" + GOOD)
    _write(tmp_path, "src/c.vhd", "-- Megafunction Wizard\n" + GOOD)
    check_equal(vhdl_files(tmp_path), ["src/a.vhd", "src/b.vhd", "src/c.vhd"])


PROCESS_GOOD = GOOD.replace(
    "end architecture rtl;",
    "    -- Registrador\n    proc_x : process (i_d0) is\n    begin\n"
    "    end process proc_x;\n\nend architecture rtl;",
)

MEGAFUNCTION = GOOD.replace(
    "library ieee;", "library altera_mf;\nlibrary ieee;"
).replace("inst_sub : entity work.other", "inst_sub : component {name}")


def _full(tmp_path: Path, text: str) -> list[str]:
    """Roda toda regra do `vsg.yaml` sobre um único fonte."""
    _write(tmp_path, "src/x.vhd", text)
    return check_vhdl_style(tmp_path, full=True)


@pytest.mark.parametrize("label", ["proc_x", "proc_x_proc"])
def test_process_label_with_the_prefix_passes(
    tmp_path: Path, label: str
) -> None:
    """Rótulo que começa com `proc_` passa, com ou sem fim `_proc`."""
    text = PROCESS_GOOD.replace("proc_x", label)
    problems = _full(tmp_path, text)
    check_equal(_lines_of(problems, "process_036"), [])
    check_equal(_lines_of(problems, "process_600"), [])


@pytest.mark.parametrize("label", ["x", "p_x"])
def test_process_label_without_the_prefix_fails(
    tmp_path: Path, label: str
) -> None:
    """O rótulo e o do `end process` são acusados."""
    text = PROCESS_GOOD.replace("proc_x", label)
    problems = _full(tmp_path, text)
    check_equal(
        _lines_of(problems, "process_036"),
        [_line_of(text, "process (i_d0)"), _line_of(text, "end process")],
    )


def test_process_without_a_label_fails(tmp_path: Path) -> None:
    """O processo sem rótulo é acusado pela `process_016`."""
    text = PROCESS_GOOD.replace("proc_x : process", "process").replace(
        "end process proc_x", "end process"
    )
    check(_lines_of(_full(tmp_path, text), "process_016"), "process_016")


def test_the_other_prefix_rules_apply_their_prefix(tmp_path: Path) -> None:
    """Portas, instâncias e generates respeitam o prefixo."""
    text = GOOD.replace("i_sel", "sel_i").replace("inst_sub", "gen_sub")
    text = text.replace("o_out", "i_out")
    problems = _full(tmp_path, text)
    for rule in ("port_600", "port_601", "instantiation_601"):
        check(_lines_of(problems, rule), rule)
    text = GOOD.replace(
        "    inst_sub",
        "    g_x : for k in 0 to 1 generate\n    end generate g_x;\n\n"
        "    inst_sub",
    )
    check(_lines_of(_full(tmp_path, text), "generate_017"), "generate_017")
    text = text.replace("g_x", "gen_x")
    check_equal(_lines_of(_full(tmp_path, text), "generate_017"), [])


@pytest.mark.parametrize("name", ["altsyncram", "sld_virtual_jtag"])
def test_vendor_primitive_component_is_accepted(
    tmp_path: Path, name: str
) -> None:
    """Uma primitiva listada passa com a biblioteca visível."""
    text = MEGAFUNCTION.format(name=name)
    problems = _full(tmp_path, text)
    check_equal(_lines_of(problems, "component_900"), [])
    check_equal(_lines_of(problems, "instantiation_034"), [])


def test_vendor_primitive_instance_without_keyword_is_accepted(
    tmp_path: Path,
) -> None:
    """`inst_x : altsyncram` passa com `use altera_mf...` visível."""
    text = GOOD.replace(
        "library ieee;",
        "library ieee;\nuse altera_mf.altera_mf_components.all;",
    ).replace("inst_sub : entity work.other", "inst_sub : altsyncram")
    check_equal(_rule_lines(tmp_path, text, "component_900"), [])


def test_vendor_primitive_component_declaration_is_accepted(
    tmp_path: Path,
) -> None:
    """A declaração de uma primitiva listada também passa."""
    text = MEGAFUNCTION.format(name="altsyncram").replace(
        "    -- Sinal interno\n",
        "    component altsyncram is\n    end component altsyncram;\n"
        "    -- Sinal interno\n",
    )
    check_equal(_rule_lines(tmp_path, text, "component_900"), [])


@pytest.mark.parametrize(
    "name", ["rom_1r", "sram_1rw", "sram_2rw", "io_pad_bidir"]
)
def test_asic_macro_component_needs_no_library(
    tmp_path: Path, name: str
) -> None:
    """Uma macro do alvo ASIC não tem unidade VHDL nem biblioteca."""
    text = GOOD.replace(
        "inst_sub : entity work.other", f"inst_sub : component {name}"
    )
    check_equal(_rule_lines(tmp_path, text, "component_900"), [])


def test_generated_pll_component_needs_no_library(tmp_path: Path) -> None:
    """`sdram_platform_pll` passa num arquivo sem `altera_mf`."""
    text = GOOD.replace(
        "inst_sub : entity work.other",
        "inst_sub : component sdram_platform_pll",
    )
    check_equal(_rule_lines(tmp_path, text, "component_900"), [])


def test_vendor_primitive_needs_the_library(tmp_path: Path) -> None:
    """Sem `altera_mf` visível a primitiva é acusada."""
    text = GOOD.replace(
        "inst_sub : entity work.other", "inst_sub : component altsyncram"
    )
    check_equal(
        _rule_lines(tmp_path, text, "component_900"),
        [_line_of(text, "altsyncram")],
    )


@pytest.mark.parametrize("name", ["meu_bloco", "pll_0002"])
def test_component_outside_the_list_is_reported(
    tmp_path: Path, name: str
) -> None:
    """Bloco nosso e PLL gerado falham mesmo com a biblioteca."""
    text = MEGAFUNCTION.format(name=name)
    check_equal(
        _rule_lines(tmp_path, text, "component_900"),
        [_line_of(text, name)],
    )


def test_aligned_others_arrow_is_not_reported(tmp_path: Path) -> None:
    """A seta que a correção alinha após `others` passa."""
    text = GOOD.replace(
        "    signal sel : std_logic;",
        "    signal sel : std_logic;\n    -- Vetor\n"
        "    signal vec : std_logic_vector(3 downto 0)"
        " := (others           => '0');",
    )
    check_equal(
        _lines_of(_full(tmp_path, text), "element_association_100"), []
    )


def test_instance_by_component_name_is_forbidden(tmp_path: Path) -> None:
    """A instância `inst_x : name` sem `entity` é um component."""
    text = GOOD.replace(
        "inst_sub : entity work.other", "inst_sub : altsyncram"
    )
    check_equal(
        _rule_lines(tmp_path, text, "component_900"),
        [_line_of(text, "altsyncram")],
    )


def test_paths_yaml_can_leave_out_more_files(tmp_path: Path) -> None:
    """Os globs de `tree.vhdl_style.exclude` não são listados."""
    _write(tmp_path, "src/gerado/a.vhd", "entity a is end;\n")
    _write(tmp_path, "src/b.vhd", GOOD)
    _write(
        tmp_path,
        "paths.yaml",
        "tree:\n  vhdl_style:\n    exclude: [src/gerado/*.vhd]\n",
    )
    check_equal(vhdl_files(tmp_path), ["src/b.vhd"])


def test_the_scope_is_src_and_the_tests_folder(tmp_path: Path) -> None:
    """Só `src/**` e `tests/vhdl/*.vhd` são listados."""
    for name in (
        "src/a/b/c.vhd",
        "tests/vhdl/t.vhd",
        "tests/vhdl/deep/t.vhd",
        "other/x.vhd",
        "x.vhd",
    ):
        _write(tmp_path, name, GOOD)
    check_equal(vhdl_files(tmp_path), ["src/a/b/c.vhd", "tests/vhdl/t.vhd"])


def test_submodules_are_left_out(tmp_path: Path) -> None:
    """Os arquivos de `src/common` (submódulo) não são listados."""
    _write(tmp_path, "src/common/a.vhd", GOOD)
    _write(tmp_path, "src/b.vhd", GOOD)
    _write(
        tmp_path,
        ".gitmodules",
        '[submodule "common"]\n\tpath = src/common\n\turl = x\n',
    )
    check_equal(vhdl_files(tmp_path), ["src/b.vhd"])


def test_board_files_are_listed_apart(tmp_path: Path) -> None:
    """Os topos de `cyclone-v/` só vêm com `board`."""
    _write(tmp_path, "src/a.vhd", GOOD)
    _write(tmp_path, "src/Cyclone-V/top.vhd", GOOD)
    check_equal(vhdl_files(tmp_path), ["src/a.vhd"])
    check_equal(vhdl_files(tmp_path, board=True), ["src/Cyclone-V/top.vhd"])


def test_board_files_follow_the_rules_but_not_the_naming(
    tmp_path: Path,
) -> None:
    """Um topo de placa mantém os nomes de pino e pede cabeçalho."""
    body = GOOD.removeprefix(HEADER)
    pins = body.replace("i_sel", "KEY").replace("WIDTH_MAX", "width_max")
    _write(tmp_path, "src/cyclone-v/top.vhd", HEADER + pins)
    check_false(check_vhdl_style(tmp_path))
    _write(tmp_path, "src/cyclone-v/top.vhd", pins)
    check_equal(_lines_of(check_vhdl_style(tmp_path), "header_900"), [1])


def test_the_gate_accepts_what_only_the_full_check_rejects(
    tmp_path: Path,
) -> None:
    """Uma linha longa passa no portão e falha no `full`."""
    text = GOOD.replace("    -- Sinal interno\n", "    -- " + "x" * 130 + "\n")
    _write(tmp_path, "src/x.vhd", text)
    check_false(check_vhdl_style(tmp_path))
    problems = check_vhdl_style(tmp_path, full=True)
    check_in("length_001", "\n".join(problems))


def test_the_packaged_data_exist() -> None:
    """A configuração, a camada e as regras locais são arquivos."""
    check(CONFIG.is_file())
    check(BOARD_CONFIG.is_file())
    names = {path.name for path in LOCAL_RULES.glob("*_900.py")}
    check_equal(
        names,
        {
            "header_900.py",
            "library_900.py",
            "component_900.py",
            "port_map_900.py",
            "docstring_900.py",
        },
    )


def test_local_rule_messages_are_in_portuguese(tmp_path: Path) -> None:
    """As mensagens citam a seção do CONTRIBUTING."""
    text = GOOD.replace("i_a => i_d0,", "i_d0,")
    problems = _violations(tmp_path, text)
    check_in("CONTRIBUTING", problems[0])


def _args(root: Path, **extra: object) -> argparse.Namespace:
    """Monta o namespace de um subcomando vhdl."""
    return argparse.Namespace(root=str(root), full=False, board=False, **extra)


def test_cmd_check_vhdl_style_exit_status(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """O comando imprime OK ou sai com 1 listando as violações."""
    _write(tmp_path, "src/x.vhd", GOOD)
    cmd_check_vhdl_style(_args(tmp_path))
    check_in("vhdl style OK", capsys.readouterr().out)
    _write(tmp_path, "src/x.vhd", ENTITY)
    with pytest.raises(SystemExit) as raised:
        cmd_check_vhdl_style(_args(tmp_path))
    check_equal(raised.value.code, 1)
    check_in("header_900", capsys.readouterr().err)


def test_the_vsg_subcommands_print_paths_and_files(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Os subcomandos imprimem a config, as regras e os arquivos."""
    cmd_vsg_config(_args(tmp_path))
    check_equal(capsys.readouterr().out.strip(), str(CONFIG))
    cmd_vsg_config(argparse.Namespace(board=True))
    check_equal(capsys.readouterr().out.strip(), str(BOARD_CONFIG))
    cmd_vsg_rules(_args(tmp_path))
    check_equal(capsys.readouterr().out.strip(), str(LOCAL_RULES))
    _write(tmp_path, "src/x.vhd", GOOD)
    cmd_vhdl_files(_args(tmp_path))
    check_equal(capsys.readouterr().out.strip(), "src/x.vhd")


def test_the_subcommands_are_registered_without_a_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Os subcomandos rodam sem `--config`."""
    _write(tmp_path, "src/x.vhd", GOOD)
    for command in ("vsg-config", "vsg-rules", "vhdl-files"):
        monkeypatch.setattr(
            "sys.argv", ["riscv-tools", "--root", str(tmp_path), command]
        )
        cli.main()
    check_in("src/x.vhd", capsys.readouterr().out)


def test_an_empty_file_is_reported_not_a_crash(tmp_path: Path) -> None:
    """Um `.vhd` vazio não tem cabeçalho."""
    problems = _violations(tmp_path, "")
    check_equal(_lines_of(problems, "header_900"), [1])


@pytest.mark.parametrize(
    "rule", ["header_900", "docstring_900"], ids=["header", "docstring"]
)
def test_the_messages_cite_section_three(tmp_path: Path, rule: str) -> None:
    """Cabeçalho e docstrings são a seção 3 do guia de VHDL."""
    text = ENTITY.replace(
        "entity e is", "entity e is\n  port (i_a : in std_logic);"
    )
    problems = _violations(tmp_path, text)
    found = [line for line in problems if f"){rule} -- " in line]
    check(bool(found))
    check(all("seção 3)" in line for line in found))


@pytest.mark.parametrize(
    "family", ["cyclone-iv-e", "max-10", "cyclone-10-lp", "cyclone-v-soc"]
)
def test_the_tops_of_every_family_are_apart(
    tmp_path: Path, family: str
) -> None:
    """Uma plataforma do `new-project` fica na pasta da família."""
    for name in (f"src/{family}/p/top.vhd", "src/test/board/de0-cv/sim.vhd"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("")
    check_equal(vhdl_files(tmp_path, board=True), [f"src/{family}/p/top.vhd"])
    check_equal(vhdl_files(tmp_path), ["src/test/board/de0-cv/sim.vhd"])
