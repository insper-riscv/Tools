"""Constrói e roda a suíte de certificação ACT4 no cocotb/GHDL.

São duas etapas:

1. `build_elfs` roda o `make` do próprio ACT4 para compilar os ELFs
   autoverificáveis do alvo ACT4 deste projeto (act.target_config).
2. `run_suite` divide cada ELF por endereço nas imagens que a simulação
   carrega (código nas memórias de instruções e de boot, dados na memória
   de dados) e o roda no mesmo toplevel cocotb/GHDL da suíte normal. Os
   testes ACT4 avisam o fim pelo tohost do HTIF, não pelo resultado
   PASS/FAIL da suíte normal.

Não há hardware envolvido nem golden, e cada teste se confere.
"""

from pathlib import Path
from typing import Any

import yaml

from riscv_tools import proc, sim_runner
from riscv_tools.certify.images import (
    write_flash_images,
    write_images,
    write_sdram_images,
)
from riscv_tools.sim_runner.generics import (
    merged_to_declared,
    without_undeclared_off,
)

_ACT_TEST_MODULE = "tools.riscv_build.act.sim.test_act"


_ACT_SDRAM_TEST_MODULE = "tools.riscv_build.act.sim.test_act_sdram"


def target_name(target_config: Path) -> str:
    """Lê o campo `name:` de um test_config.yaml do ACT4.

    Parameters
    ----------
    target_config : Path
        Caminho do test_config.yaml do alvo ACT4.

    Returns
    -------
    str
        O valor de `name:`. O ACT4 constrói os ELFs desta configuração em
        `<vendor_dir>/work/<name>/elfs/` (veja o Makefile de
        vendor/riscv-arch-test: `WORKDIR/$(config-name)`).
    """
    data = yaml.safe_load(target_config.read_text())
    return str(data["name"])


def build_elfs(
    vendor_dir: Path, target_config: Path, extensions: str, jobs: int
) -> Path:
    """Constrói os ELFs autoverificáveis do alvo ACT4 deste projeto.

    Parameters
    ----------
    vendor_dir : Path
        O checkout fixado de vendor/riscv-arch-test (a raiz do framework
        ACT4, com o seu próprio Makefile).
    target_config : Path
        O test_config.yaml do alvo ACT4 deste projeto (act.target_config
        no config.yaml), passado ao `make` como caminho absoluto.
    extensions : str
        Lista de extensões separada por vírgulas (act.extensions no
        config.yaml, por exemplo "I,M"), repassada como EXTENSIONS= do
        `make`.
    jobs : int
        Repassado como JOBS= do `make` (0 detecta sozinho, o padrão do
        ACT4).

    Returns
    -------
    Path
        `<vendor_dir>/work/<target-name>/elfs`, onde os ELFs recém
        construídos ficaram.

    Raises
    ------
    subprocess.CalledProcessError
        O `make` saiu com erro (por exemplo, erro de compilação ou o
        toolchain Ruby/Bundler/UDB que o Makefile do ACT4 exige não está
        instalado; veja certification.yml).
    """
    proc.run_streaming(
        [
            "make",
            f"CONFIG_FILES={target_config.resolve()}",
            f"EXTENSIONS={extensions}",
            f"JOBS={jobs}",
        ],
        cwd=vendor_dir,
    )
    return vendor_dir / "work" / target_name(target_config) / "elfs"


def discover_elfs(elfs_dir: Path) -> list[Path]:
    """Acha todos os ELFs autoverificáveis que `build_elfs` produziu.

    Parameters
    ----------
    elfs_dir : Path
        O retorno de `build_elfs`.

    Returns
    -------
    list of Path
        Todo `*.elf` sob elfs_dir, ordenado, SEM os `*.sig.elf` (uma
        construção à parte, em modo de assinatura, que o ACT4 faz para a
        comparação com o Sail do `make coverage`, irrelevante aqui, pois
        este projeto só roda a construção `.elf` autoverificável; veja a
        docstring do módulo certify/core.py).
    """
    return sorted(
        p for p in elfs_dir.rglob("*.elf") if not p.name.endswith(".sig.elf")
    )


def _target_elfs(
    vendor_dir: Path,
    target_config: Path,
    extensions: str,
    how: tuple[int, bool],
) -> list[Path]:
    """Lista os ELFs de um alvo ACT4, construindo antes se pedido.

    Parameters
    ----------
    vendor_dir : Path
        O checkout do ACT4.
    target_config : Path
        O test_config.yaml do alvo.
    extensions : str
        Lista de extensões separada por vírgulas repassada ao `make`.
    how : tuple of (int, bool)
        O paralelismo do `make` e se constrói. Com False usa os ELFs de
        uma construção anterior.

    Returns
    -------
    list of Path
        Os ELFs do alvo, ordenados.
    """
    jobs, build = how
    if build:
        elfs_dir = build_elfs(vendor_dir, target_config, extensions, jobs)
    else:
        elfs_dir = vendor_dir / "work" / target_name(target_config) / "elfs"
    return discover_elfs(elfs_dir)


def suite_elfs(
    cfg: dict[str, Any], root: Path, *, build: bool = True
) -> list[Path]:
    """Reúne os ELFs de uma execução, com os da variante de dados.

    Um teste que reescreve o próprio código não roda numa memória de
    instruções só de leitura. Com `act.data_tests` (nomes de ELF) e
    `act.data_target_config` (um alvo ACT4 cujo linker script põe o corpo
    do teste em memória gravável), a execução tira esses testes da
    variante e o resto do alvo, e o relatório tem uma entrada por teste.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada do projeto, com act.vendor_dir,
        target_config, extensions e jobs e, opcionalmente,
        act.data_target_config, data_tests e data_extensions (as
        extensões que a variante constrói, por padrão as do alvo).
    root : Path
        O diretório raiz do projeto que consome.
    build : bool, optional
        Constrói com o `make` do próprio ACT4. Com False usa os ELFs de
        uma construção anterior.

    Returns
    -------
    list of Path
        Os ELFs a rodar, ordenados por nome.

    Raises
    ------
    FileNotFoundError
        A variante não tem ELF para um teste de `act.data_tests`.
    """
    act_cfg = cfg["act"]
    vendor_dir = root / act_cfg["vendor_dir"]
    jobs = act_cfg["jobs"]
    elfs = _target_elfs(
        vendor_dir,
        root / act_cfg["target_config"],
        act_cfg["extensions"],
        (jobs, build),
    )
    data_tests = set(act_cfg.get("data_tests") or [])
    if not data_tests:
        return elfs
    ram_elfs = [
        e
        for e in _target_elfs(
            vendor_dir,
            root / act_cfg["data_target_config"],
            act_cfg.get("data_extensions") or act_cfg["extensions"],
            (jobs, build),
        )
        if e.stem in data_tests
    ]
    missing = data_tests - {e.stem for e in ram_elfs}
    if missing:
        raise FileNotFoundError(f"no data variant ELF for {sorted(missing)}")
    kept = [e for e in elfs if e.stem not in data_tests]
    return sorted(kept + ram_elfs, key=lambda e: e.name)


def _write_elf_images(
    act_cfg: dict[str, Any], elf: Path, test_build_dir: Path
) -> dict[str, Path]:
    """Escreve as imagens de um ELF para a plataforma da configuração.

    Parameters
    ----------
    act_cfg : dict of {str: Any}
        A seção `act` da configuração.
    elf : Path
        O ELF a converter.
    test_build_dir : Path
        Para onde vão as imagens.

    Returns
    -------
    dict of {str: Path}
        Os caminhos das imagens, com as chaves de `write_images`,
        `write_sdram_images` ou `write_flash_images`.
    """
    if act_cfg.get("flash_base") is not None:
        return write_flash_images(
            elf,
            test_build_dir,
            elf.stem,
            flash_base=int(str(act_cfg["flash_base"]), 0),
            sdram_base=int(str(act_cfg["sdram_base"]), 0),
        )
    if act_cfg.get("sdram_base") is not None:
        return write_sdram_images(
            elf,
            test_build_dir,
            elf.stem,
            sdram_base=int(str(act_cfg["sdram_base"]), 0),
        )
    return write_images(
        elf,
        test_build_dir,
        elf.stem,
        data_base=int(str(act_cfg["data_base"]), 0),
        boot_bytes=int(str(act_cfg["boot_memory_bytes"]), 0),
    )


def _run_elf(
    cfg: dict[str, Any],
    elf: Path,
    test_build_dir: Path,
    inputs: sim_runner.SimInputs,
    parameter_templates: dict[str, Any],
) -> bool:
    """Converte um ELF em imagens e o roda no cocotb/GHDL.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada do projeto.
    elf : Path
        O ELF a rodar.
    test_build_dir : Path
        O diretório de construção daquele ELF.
    inputs : sim_runner.SimInputs
        As fontes, bibliotecas e generics de `sim:`.
    parameter_templates : dict of {str: Any}
        Os generics da simulação, strings formatadas com os caminhos das
        imagens.

    Returns
    -------
    bool
        Se o ELF passou.
    """
    act_cfg = cfg["act"]
    images = _write_elf_images(act_cfg, elf, test_build_dir)
    paths = {key: str(path.resolve()) for key, path in images.items()}
    parameters = {
        k: sim_runner.fill_template(v, paths)
        for k, v in parameter_templates.items()
    }
    # O ACT4 só grava .hex: os nomes das imagens .mif ficam vazios,
    # como no `sim` com `sim.image: hex`.
    names = {
        **paths,
        "boot_memory_hex_path": paths.get("boot_hex_path", ""),
        "mif_path": "",
        "boot_memory_mif_path": "",
    }
    sdram = act_cfg.get("sdram_base") is not None
    settings = sim_runner.sim_settings(cfg["sim"], names)
    return sim_runner.run_test(
        toplevel=cfg["sim"]["toplevel"],
        vhdl_sources=inputs.vhdl_sources,
        ghdl_std=cfg["sim"]["ghdl_std"],
        test_module=_ACT_SDRAM_TEST_MODULE if sdram else _ACT_TEST_MODULE,
        hex_path=images["hex_path"],
        test_name=elf.stem,
        build_dir=test_build_dir / "sim_work",
        parameters=without_undeclared_off(parameters, inputs.declared),
        libraries_dir=inputs.libraries_dir,
        ghdl_flags=settings["ghdl_flags"],
        run_files=settings["run_files"],
        extra_env=settings["extra_env"],
        # As memórias são arrays grandes, que o GHDL recusa pôr na pilha
        # por padrão.
        ghdl_run_flags=["--max-stack-alloc=0"],
    )


def run_suite(
    cfg: dict[str, Any], root: Path, build_dir: Path
) -> dict[str, bool]:
    """Constrói e roda no cocotb/GHDL todo ELF ACT4 deste alvo.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada do projeto, da qual usa as seções act e
        sim.
    root : Path
        A raiz do projeto. act.vendor_dir, act.target_config e
        sim.vhdl_sources são resolvidos ali.
    build_dir : Path
        Para onde vão as imagens convertidas e os artefatos do GHDL de
        cada ELF.

    Returns
    -------
    dict of {str: bool}
        {radical do ELF: passou}, em ordem.
    """
    sim_runner.extend_python_path(
        root, [".", *(cfg["sim"].get("python_path") or [])]
    )
    act_cfg = cfg["act"]
    elfs = suite_elfs(cfg, root)
    if not elfs:
        print(f"No ELFs found for {act_cfg['target_config']}; nothing to run")
        return {}

    inputs = sim_runner.sim_inputs(cfg["sim"], root, build_dir)
    parameter_templates = merged_to_declared(
        cfg["sim"].get("parameters") or {},
        act_cfg.get("sim_parameters") or {},
        inputs.declared,
    )

    results: dict[str, bool] = {}
    for elf in elfs:
        name = elf.stem
        print(f"\n=== {name} ===")
        test_build_dir = build_dir / name
        test_build_dir.mkdir(parents=True, exist_ok=True)
        results[name] = _run_elf(
            cfg, elf, test_build_dir, inputs, parameter_templates
        )
        print(f"{name}: {'PASS' if results[name] else 'FAIL'}")

    return results
