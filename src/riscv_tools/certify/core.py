"""Build and run the ACT4 certification suite under cocotb/GHDL.

Two stages:

1. `build_elfs` runs ACT4's own `make` to compile the self-checking
   ELFs of this project's ACT4 target (act.target_config).
2. `run_suite` splits each ELF by address into the images the
   simulation loads (code into the instruction memory and the boot
   memory, data into the data memory) and runs it on the same
   cocotb/GHDL toplevel as the regular suite. ACT4 tests signal
   completion through HTIF tohost, not through the PASS/FAIL result of
   the regular suite.

No hardware is involved, and there is no golden: each test checks
itself.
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
    """Read an ACT4 test_config.yaml's own `name:` field.

    Parameters
    ----------
    target_config : Path
        Path to the ACT4 target's test_config.yaml.

    Returns
    -------
    str
        The `name:` value; ACT4 builds this config's ELFs into
        `<vendor_dir>/work/<name>/elfs/` (see vendor/riscv-arch-test's
        own Makefile: `WORKDIR/$(config-name)`).
    """
    data = yaml.safe_load(target_config.read_text())
    return str(data["name"])


def build_elfs(
    vendor_dir: Path, target_config: Path, extensions: str, jobs: int
) -> Path:
    """Build the self-checking ELFs of this project's ACT4 target.

    Parameters
    ----------
    vendor_dir : Path
        The vendored, pinned vendor/riscv-arch-test checkout (ACT4
        framework root, has its own top-level Makefile).
    target_config : Path
        This project's ACT4 target test_config.yaml (act.target_config
        in config.yaml), passed to `make` as an absolute path.
    extensions : str
        Comma-separated extension list (act.extensions in config.yaml,
        e.g. "I,M"), forwarded as `make`'s own EXTENSIONS=.
    jobs : int
        Forwarded as `make`'s own JOBS= (0 = auto-detect, ACT4's own
        default).

    Returns
    -------
    Path
        `<vendor_dir>/work/<target-name>/elfs`, where the just-built
        ELFs landed.

    Raises
    ------
    subprocess.CalledProcessError
        `make` exited non-zero (e.g. a compile error, or the Ruby/
        Bundler/UDB toolchain ACT4's own Makefile requires isn't
        installed; see certification.yml).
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
    """Find every self-checking ELF `build_elfs` produced.

    Parameters
    ----------
    elfs_dir : Path
        `build_elfs`'s own return value.

    Returns
    -------
    list of Path
        Every `*.elf` under elfs_dir, sorted, EXCLUDING `*.sig.elf`
        (a separate signature-mode build ACT4 produces for
        `make coverage`'s Sail-comparison flow, irrelevant here,
        this project only runs the self-checking `.elf` build; see
        certify/core.py's own module docstring).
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
    """List the ELFs of one ACT4 target, building them first when asked.

    Parameters
    ----------
    vendor_dir : Path
        The vendored ACT4 checkout.
    target_config : Path
        The target's test_config.yaml.
    extensions : str
        Comma-separated extension list forwarded to `make`.
    how : tuple of (int, bool)
        The `make` parallelism and whether to build; with False the ELFs
        of an earlier build are used.

    Returns
    -------
    list of Path
        The ELFs of the target, sorted.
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
    """Collect the ELFs of a run, with the data memory variant's.

    A test that rewrites its own code cannot run from a read-only
    instruction memory. With `act.data_tests` (ELF names) and
    `act.data_target_config` (an ACT4 target whose linker script puts
    the body of the test in writable memory) the run takes those tests
    from the variant and the rest from the target, so the report has one
    entry per test.

    Parameters
    ----------
    cfg : dict of {str: Any}
        The merged project config: act.vendor_dir, target_config,
        extensions and jobs, and optionally act.data_target_config,
        data_tests and data_extensions (the extensions the variant
        builds, the target's own by default).
    root : Path
        The consuming project's root directory.
    build : bool, optional
        Build with ACT4's own `make`; with False the ELFs of an earlier
        build are used.

    Returns
    -------
    list of Path
        The ELFs to run, sorted by name.

    Raises
    ------
    FileNotFoundError
        The variant has no ELF for a test of `act.data_tests`.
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
    """Write the images of one ELF for the platform the config picks.

    Parameters
    ----------
    act_cfg : dict of {str: Any}
        The `act` section of the config.
    elf : Path
        The ELF to convert.
    test_build_dir : Path
        Where the images go.

    Returns
    -------
    dict of {str: Path}
        The image paths, keyed as `write_images`, `write_sdram_images`
        or `write_flash_images` keys them.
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
    """Convert one ELF to images and run it under cocotb/GHDL.

    Parameters
    ----------
    cfg : dict of {str: Any}
        The merged project config.
    elf : Path
        The ELF to run.
    test_build_dir : Path
        The per-ELF build directory.
    inputs : sim_runner.SimInputs
        The sources, libraries and generics of `sim:`.
    parameter_templates : dict of {str: Any}
        The simulation generics, strings formatted with image paths.

    Returns
    -------
    bool
        Whether the ELF passed.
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
        # the memories are big arrays, which GHDL refuses to put on
        # the stack by default
        ghdl_run_flags=["--max-stack-alloc=0"],
    )


def run_suite(
    cfg: dict[str, Any], root: Path, build_dir: Path
) -> dict[str, bool]:
    """Build then run every ACT4 ELF of this target under cocotb/GHDL.

    Parameters
    ----------
    cfg : dict of {str: Any}
        The merged project config; uses its act and sim sections.
    root : Path
        The project root; act.vendor_dir, act.target_config and
        sim.vhdl_sources resolve there.
    build_dir : Path
        Where the converted images and the per-ELF GHDL artifacts go.

    Returns
    -------
    dict of {str: bool}
        {elf stem: passed}, in sorted order.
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
