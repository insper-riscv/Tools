"""Conduz a simulação cocotb/GHDL dos testes de um projeto.

O módulo de teste cocotb do próprio projeto conhece a hierarquia de
sinais VHDL e consulta o tohost a partir dos sinais simulados. Este
módulo usa o `cocotb_tools.runner` (cocotb 2.0 ou mais novo).
"""

import shutil
from pathlib import Path
from typing import Any, NotRequired, Required, TypedDict, Unpack

from cocotb_tools.check_results import get_results
from cocotb_tools.runner import VHDL, get_runner

from riscv_tools.sim_runner.memories import raise_stack_limit


class RunOptions(TypedDict):
    """Os ajustes por nome de `run_test`, além do próprio design."""

    test_name: Required[str]
    build_dir: Required[Path]
    parameters: NotRequired[dict[str, Any] | None]
    data_base: NotRequired[int]
    golden_path: NotRequired[Path | None]
    ghdl_flags: NotRequired[list[str] | None]
    libraries_dir: NotRequired[Path | None]
    run_files: NotRequired[dict[str, Path] | None]
    extra_env: NotRequired[dict[str, str] | None]
    ghdl_run_flags: NotRequired[list[str] | None]


def run_test(
    toplevel: str,
    vhdl_sources: list[str],
    ghdl_std: str,
    test_module: str,
    hex_path: Path,
    **options: Unpack[RunOptions],
) -> bool:
    """Constrói (se preciso) e roda um teste sob cocotb/GHDL.

    Parameters
    ----------
    toplevel : str
        Entidade VHDL de topo (sim.toplevel).
    vhdl_sources : list of str
        Arquivos VHDL em ordem de dependência (sim.vhdl_sources).
    ghdl_std : str
        Valor de `--std=` do GHDL (sim.ghdl_std, por exemplo "08").
    test_module : str
        O módulo de teste cocotb do projeto (sim.test_module). Ele lê a
        imagem da memória de instruções de INSTR_HEX e o nome do teste
        de TEST_NAME.
    hex_path : Path
        O .hex compilado deste teste.
    **options : Unpack[RunOptions]
        Ajustes por nome. `test_name` e `build_dir` são obrigatórios.
    test_name : str
        O nome deste teste, passado como TEST_NAME.
    build_dir : Path
        Diretório de construção e execução do GHDL, um por teste.
    data_base : int, optional
        memory.data_base, passado como DATA_BASE. O padrão é 0.
    golden_path : Path, optional
        golden.json de um teste do tipo "memory", passado como
        GOLDEN_PATH. None o omite.
    parameters : dict of {str: Any}, optional
        Generics VHDL do toplevel (sim.parameters), aplicados no passo
        de execução. Por padrão, nenhum.
    ghdl_flags : list of str, optional
        Argumentos extras do GHDL (sim.ghdl_flags).
    libraries_dir : Path, optional
        Onde as bibliotecas extras foram analisadas; o GHDL recebe `-P`.
    run_files : dict of {str: Path}, optional
        {nome: origem} copiados para build_dir antes da execução.
    extra_env : dict of {str: str}, optional
        Variáveis de ambiente para o módulo de teste (sim.env).
    ghdl_run_flags : list of str, optional
        Opções de simulação do GHDL (por exemplo `--max-stack-alloc=0`).

    Returns
    -------
    bool
        True se todos os casos de teste do cocotb passaram.

    Raises
    ------
    SystemExit
        O cocotb não produziu o results.xml (a simulação quebrou).
    """
    build_dir = options["build_dir"]
    ghdl_args = _ghdl_args(
        ghdl_std, options.get("ghdl_flags"), options.get("libraries_dir")
    )

    raise_stack_limit()
    runner = get_runner("ghdl")
    runner.build(
        sources=[VHDL(Path(p)) for p in vhdl_sources],
        hdl_toplevel=toplevel,
        always=True,
        build_dir=build_dir,
        build_args=ghdl_args,
    )

    # O GHDL roda em build_dir (test_dir usa ele por padrão), então um
    # arquivo que o design abre por um nome fixo vai para lá.
    for name, source in (options.get("run_files") or {}).items():
        shutil.copyfile(source, Path(build_dir) / name)

    # O results.xml ganha um nome fixo, para os resultados serem lidos
    # logo abaixo.
    results_xml = Path(build_dir) / "results.xml"
    # O arquivo de uma execução anterior no mesmo diretório passaria
    # por resultado desta se a simulação quebrasse antes de escrevê-lo.
    results_xml.unlink(missing_ok=True)

    # O Runner.test() levanta SystemExit quando algum caso de teste
    # falha, mesmo que a simulação tenha terminado e escrito um
    # results.xml normal. Um teste que falha é um resultado esperado,
    # então o SystemExit é capturado e vira um retorno False; só a falta
    # do results.xml (uma quebra antes de existir qualquer resultado) se
    # propaga.
    try:
        runner.test(
            hdl_toplevel=toplevel,
            hdl_toplevel_lang="vhdl",
            test_module=test_module,
            build_dir=build_dir,
            # O passo de execução do GHDL (`ghdl -r`) também precisa de
            # --std=, e não só a análise e a elaboração: sem ele o `-r`
            # não acha uma entidade analisada num padrão diferente do
            # default, porque o GHDL guarda o estado das bibliotecas por
            # padrão.
            test_args=ghdl_args,
            # O GHDL só aceita uma opção de simulação depois da unidade
            # de topo, que é onde o cocotb põe os plusargs
            plusargs=options.get("ghdl_run_flags") or [],
            results_xml=str(results_xml),
            extra_env=_test_env(hex_path, options),
            parameters=options.get("parameters"),
        )
    except SystemExit:
        if not results_xml.is_file():
            raise
    _num_tests, num_failed = get_results(results_xml)
    return num_failed == 0


def _ghdl_args(
    ghdl_std: str, ghdl_flags: list[str] | None, libraries_dir: Path | None
) -> list[str]:
    """Monta os argumentos que todo passo do GHDL precisa.

    Parameters
    ----------
    ghdl_std : str
        Valor de `--std=` do GHDL.
    ghdl_flags : list of str or None
        Argumentos extras do GHDL (sim.ghdl_flags).
    libraries_dir : Path or None
        Onde as bibliotecas extras do design foram analisadas, se
        houver.

    Returns
    -------
    list of str
        O padrão, as flags extras e a localização das bibliotecas.
    """
    args = [f"--std={ghdl_std}", *(ghdl_flags or [])]
    if libraries_dir is not None:
        args.append(f"-P{libraries_dir.resolve()}")
    return args


def _test_env(hex_path: Path, options: RunOptions) -> dict[str, str]:
    """Monta o ambiente que o módulo de teste cocotb lê.

    Parameters
    ----------
    hex_path : Path
        O .hex compilado deste teste.
    options : RunOptions
        Os ajustes por nome de run_test.

    Returns
    -------
    dict of {str: str}
        sim.env mais INSTR_HEX, TEST_NAME, DATA_BASE e GOLDEN_PATH.
    """
    golden_path = options.get("golden_path")
    return {
        **(options.get("extra_env") or {}),
        "INSTR_HEX": str(Path(hex_path).resolve()),
        "TEST_NAME": options["test_name"],
        "DATA_BASE": str(options.get("data_base", 0)),
        "GOLDEN_PATH": str(Path(golden_path).resolve()) if golden_path else "",
    }
