"""O subcomando `compile`."""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from riscv_tools import (
    bin_to_image,
    flash_image,
    nor_program,
)
from riscv_tools import c_to_asm as c_to_asm_mod
from riscv_tools import compiler as compiler_mod
from riscv_tools.cli.common import overrides_from, project_root
from riscv_tools.cli.discovery import CTest, discover_tests
from riscv_tools.cli.project import generate_c_golden, write_sim_hex
from riscv_tools.cli.test_names import split_test_name_groups
from riscv_tools.cli.toolchain import build_setup
from riscv_tools.config_schema import isa_of, toolchain_of, view
from riscv_tools.config_views import (
    BuildDir,
    IncludeDir,
    InstrMemory,
    NorProgrammer,
)
from riscv_tools.settings import load_config


def cmd_compile(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools compile`.

    Constrói cada teste de paths.c_dir/paths.asm_dir em .mif/.hex mais o
    manifest.json combinado, ou em arquivos .s legíveis (sem manifest)
    com --emit asm. Tanto "real" (--emit mif) como "sim" (--emit hex)
    constroem todos os testes e anexam ao manifest o golden.json de um
    teste do tipo "memory", para a simulação conferir a memória de dados
    final contra o golden como a execução na placa faz.

    Parameters
    ----------
    args : argparse.Namespace
        Opções lidas do `compile`, com config, root, emit ("mif", "hex"
        ou "asm"), manifest (caminho do manifest.json combinado, padrão
        <build_dir>/manifest.json), manifest_per_test (modelo de caminho
        com "{name}", que escreve também um manifest por teste) e o
        opcional only (nomes de teste repetíveis e separados por
        vírgula, que constrói só esses, e o manifest só lista eles).

    Returns
    -------
    None
        Sai com status 1 se não há testes, se --only nomeia um teste que
        não existe ou se um teste .S do tipo "memory" não tem o
        golden.json versionado.
    """
    cfg = load_config(args.config, overrides_from(args))
    root = project_root(args)

    sources = discover_tests(root, cfg)
    if not sources:
        print(
            f"No tests found under {root / cfg['paths']['c_dir']} or "
            f"{root / cfg['paths']['asm_dir']}",
            file=sys.stderr,
        )
        sys.exit(1)
    sources = _select_sources(sources, getattr(args, "only", None))

    if args.emit == "asm":
        _compile_asm(cfg, root, sources)
        return

    is_real = args.emit == "mif"
    build_dir = (
        root
        / view(cfg, "paths", BuildDir).build_dir
        / ("real" if is_real else "sim")
    )

    manifest = [
        _compile_one(args, cfg, root, src, build_dir) for src in sources
    ]

    manifest_path = (
        Path(args.manifest) if args.manifest else build_dir / "manifest.json"
    )
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    print(f"Wrote {manifest_path} ({len(manifest)} test(s))")
    if is_real and view(cfg, "paths", NorProgrammer).nor_programmer:
        built = nor_program.build_programmer(
            cfg,
            root,
            root / view(cfg, "paths", BuildDir).build_dir / "nor_programmer",
        )
        print(f"Wrote {built}")


def _select_sources(sources: list[Path], only: list[str] | None) -> list[Path]:
    """Fica com as fontes dos testes que o `--only` pede.

    Parameters
    ----------
    sources : list of Path
        Todas as fontes de teste descobertas.
    only : list of str, optional
        Os valores repetíveis e separados por vírgula do `--only`.

    Returns
    -------
    list of Path
        Todas as fontes sem `only`, senão as nomeadas na ordem dada. Sai
        com status 1 se o `--only` está vazio ou nomeia um teste que não
        foi descoberto.
    """
    if only is None:
        return sources
    names = split_test_name_groups(only)
    by_name = {src.parent.name: src for src in sources}
    missing = [name for name in names if name not in by_name]
    if not names or missing:
        print(
            "--only needs existing tests"
            + (f", not found: {', '.join(missing)}" if missing else ""),
            file=sys.stderr,
        )
        sys.exit(1)
    return [by_name[name] for name in names]


def _compile_asm(cfg: dict[str, Any], root: Path, sources: list[Path]) -> None:
    """Escreve o .s legível de cada teste (`--emit asm`).

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada do projeto.
    root : Path
        O diretório raiz do projeto que consome.
    sources : list of Path
        As fontes dos testes.
    """
    build_dir = root / view(cfg, "paths", BuildDir).build_dir / "asm"
    for src in sources:
        out = build_dir / f"{src.parent.name}.s"
        if compiler_mod.is_cxx_source(src):
            asm = compiler_mod.cxx_to_asm(build_setup(cfg, root), src, out)
        else:
            asm = c_to_asm_mod.c_to_asm(
                toolchain_of(cfg),
                isa_of(cfg),
                src,
                out,
                root / view(cfg, "paths", IncludeDir).include_dir,
            )
        print(f"Wrote {asm}")


def _compile_one(
    args: argparse.Namespace,
    cfg: dict[str, Any],
    root: Path,
    src: Path,
    build_dir: Path,
) -> dict[str, Any]:
    """Constrói um teste e o descreve como entrada do manifest.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.emit ("mif" ou "hex") e
        args.manifest_per_test.
    cfg : dict of {str: Any}
        A configuração mesclada do projeto.
    root : Path
        O diretório raiz do projeto que consome.
    src : Path
        A fonte do teste.
    build_dir : Path
        Onde as saídas são escritas.

    Returns
    -------
    dict of {str: Any}
        A entrada do manifest do teste.
    """
    name = src.parent.name
    is_real = args.emit == "mif"

    print(f"Building {src.relative_to(root)} ...")

    bin_, march, kind, timeout_s = compiler_mod.compile_test(
        build_setup(cfg, root), src, name, build_dir
    )

    entry: dict[str, Any] = {
        "name": name,
        "march": march,
        "kind": kind,
        "lang": "C" if src.suffix == ".c" else "ASM",
    }
    if is_real:
        entry["timeout_s"] = timeout_s
    _attach_image(entry, cfg, root, (build_dir, bin_), is_real)

    # Anexado igual em "real" e "sim". O testbench cocotb do sim_runner
    # compara a memória de dados vista no barramento com o golden, como
    # o orchestrator.run_one compara o dump da JTAG no hardware real,
    # então um valor calculado errado aparece na simulação.
    if kind == "memory":
        golden_path = _golden_for(cfg, root, build_dir, src, march)
        entry["golden"] = str(golden_path.relative_to(root))

    if args.manifest_per_test:
        per_test_path = Path(args.manifest_per_test.format(name=name))
        per_test_path.parent.mkdir(parents=True, exist_ok=True)
        per_test_path.write_text(json.dumps(entry, indent=2), encoding="utf-8")
        print(f"Wrote {per_test_path}")

    return entry


def _attach_image(
    entry: dict[str, Any],
    cfg: dict[str, Any],
    root: Path,
    built: tuple[Path, Path],
    is_real: bool,
) -> None:
    """Gera o .mif/.hex do binário de um teste e anota o caminho.

    A memória de instruções é endereçada crua, sem subtrair a base,
    então uma imagem ligada em memory.instr_base ganha esse número de
    palavras zero no começo, e o conteúdo cai no índice certo. Com
    memory.instr_origin (o endereço da primeira palavra do armazenamento
    da memória de instruções, 0 por padrão), o enchimento conta a partir
    dali, de modo que uma memória de instruções atrás das caches começa
    na própria base e não tem nenhum. Com `flash_image` na configuração,
    o binário é antes empacotado com a página de cabeçalho do banco dele
    (veja `image_for_config`), e a imagem começa no banco.

    Parameters
    ----------
    entry : dict of {str: Any}
        A entrada do manifest, que recebe a chave "mif" ou "hex".
    cfg : dict of {str: Any}
        A configuração mesclada do projeto.
    root : Path
        O diretório raiz do projeto que consome.
    built : tuple of (Path, Path)
        O diretório de construção e o binário plano do teste.
    is_real : bool
        Verdadeiro para .mif, falso para .hex.
    """
    build_dir, bin_ = built
    name = entry["name"]
    bin_, flash_base = flash_image.image_for_config(cfg, build_dir, name, bin_)
    instr = view(cfg, "memory", InstrMemory)
    start = flash_base if flash_base is not None else instr.instr_base
    flash_pad_words = (start - (instr.instr_origin or 0)) // 4
    if is_real:
        mif = build_dir / f"{name}.mif"
        bin_to_image.bin_to_mif(
            bin_,
            mif,
            depth=flash_pad_words + instr.instr_words,
            pad_words=flash_pad_words,
        )
        entry["mif"] = str(mif.relative_to(root))
        return
    hex_ = build_dir / f"{name}.hex"
    write_sim_hex(cfg, build_dir / name, bin_, hex_, flash_pad_words)
    entry["hex"] = str(hex_.relative_to(root))


def _golden_for(
    cfg: dict[str, Any], root: Path, build_dir: Path, src: Path, march: str
) -> Path:
    """Acha ou gera o golden.json de um teste "memory".

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada do projeto.
    root : Path
        O diretório raiz do projeto que consome.
    build_dir : Path
        Onde as saídas são escritas.
    src : Path
        A fonte do teste.
    march : str
        A string `-march=` do teste.

    Returns
    -------
    Path
        O golden, gerado num teste .c e versionado num teste .S. Sai com
        status 1 se o versionado falta.
    """
    name = src.parent.name
    if src.suffix == ".c":
        test = CTest(name=name, march=march, src=src)
        return generate_c_golden(cfg, test, build_dir, root)
    golden_path = src.parent / "golden.json"
    if not golden_path.is_file():
        print(
            f"ERROR: {name} is memory but {golden_path} is missing",
            file=sys.stderr,
        )
        sys.exit(1)
    return golden_path
