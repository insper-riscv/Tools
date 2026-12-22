"""Roda um manifesto inteiro sob cocotb/GHDL."""

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypedDict, Unpack

from riscv_tools.config_schema import view
from riscv_tools.config_views import DataBase
from riscv_tools.sim_runner.core import run_test
from riscv_tools.sim_runner.generics import (
    to_declared,
    without_undeclared_off,
)
from riscv_tools.sim_runner.inputs import (
    SimInputs,
    fill_template,
    sim_inputs,
    sim_settings,
)
from riscv_tools.sim_runner.libraries import extend_python_path

_READABLE_NAME_LIMIT = 48


def _profile_build_dir(build_dir: Path, sim_cfg: dict[str, Any]) -> Path:
    """Devolve um diretório de trabalho estável e seguro do perfil."""
    toplevel = str(sim_cfg["toplevel"])
    readable = re.sub(r"[^A-Za-z0-9_.-]+", "-", toplevel).strip("._-")
    readable = (readable or "toplevel")[:_READABLE_NAME_LIMIT]
    identity = json.dumps(
        sim_cfg, sort_keys=True, separators=(",", ":"), default=str
    )
    fingerprint = hashlib.sha256(identity.encode()).hexdigest()[:12]
    return build_dir / f"{readable}-{fingerprint}"


class BootMemoryImages(TypedDict, total=False):
    """Imagens opcionais da memória de boot que `run_suite` repassa."""

    boot_memory_hex_path: Path | None
    boot_memory_mif_path: Path | None


def _resolved(path: Path | None) -> str:
    """Devolve o caminho como texto absoluto, ou "" quando é None."""
    return str(path.resolve()) if path else ""


@dataclass(frozen=True)
class _Suite:
    """O que os testes de uma suíte compartilham, resolvido uma vez."""

    cfg: dict[str, Any]
    root: Path
    profile_build_dir: Path
    inputs: SimInputs
    boot_memories: BootMemoryImages

    def run_entry(self, entry: dict[str, Any]) -> bool:
        """Roda um teste do manifesto sob cocotb/GHDL.

        Parameters
        ----------
        entry : dict of {str: Any}
            Uma entrada do manifesto.

        Returns
        -------
        bool
            Se o teste passou.
        """
        sim_cfg = self.sim_cfg
        name = str(entry["name"])
        print(f"\n=== {name} ({entry['march']}) ===")
        image_key = "mif" if sim_cfg["image"] == "mif" else "hex"
        image_path = self.root / entry[image_key]
        # Deixa os sim.parameters, sim.run_files e sim.env do próprio
        # projeto referirem a imagem compilada deste teste (por exemplo
        # um generic VHDL que carrega a imagem da memória de instruções
        # pelo caminho, veja sim_runner.__config__) sem fixar nenhuma no
        # código. Os caminhos da memória de boot são os MESMOS para
        # todas as entradas (construídos uma vez por quem chama); ainda
        # passam pelo .format() a cada teste para o config do projeto os
        # referir como a imagem do próprio teste, por exemplo
        # `BOOT_MEMORY_FILE: "{boot_memory_hex_path}"`.
        names = {
            "hex_path": _resolved(image_path) if image_key == "hex" else "",
            "mif_path": _resolved(image_path) if image_key == "mif" else "",
            "boot_memory_hex_path": _resolved(
                self.boot_memories.get("boot_memory_hex_path")
            ),
            "boot_memory_mif_path": _resolved(
                self.boot_memories.get("boot_memory_mif_path")
            ),
        }

        templates: dict[str, Any] = sim_cfg.get("parameters") or {}
        declared = self.inputs.declared
        golden_path = (
            self.root / entry["golden"] if "golden" in entry else None
        )
        settings = sim_settings(sim_cfg, names)
        passed = run_test(
            toplevel=sim_cfg["toplevel"],
            vhdl_sources=self.inputs.vhdl_sources,
            ghdl_std=sim_cfg["ghdl_std"],
            test_module=sim_cfg["test_module"],
            hex_path=image_path,
            test_name=name,
            build_dir=self.profile_build_dir / name,
            parameters=without_undeclared_off(
                to_declared(
                    {k: fill_template(v, names) for k, v in templates.items()},
                    declared,
                ),
                declared,
            ),
            data_base=view(self.cfg, "memory", DataBase).data_base,
            golden_path=golden_path,
            libraries_dir=self.inputs.libraries_dir,
            ghdl_flags=settings["ghdl_flags"],
            run_files=settings["run_files"],
            extra_env=settings["extra_env"],
        )
        print(f"{name}: {'PASS' if passed else 'FAIL'}")
        return passed

    @property
    def sim_cfg(self) -> dict[str, Any]:
        """A seção `sim` do config."""
        return self.cfg["sim"]


def run_suite(
    cfg: dict[str, Any],
    manifest: list[dict[str, Any]],
    root: Path,
    build_dir: Path,
    **boot_memories: Unpack[BootMemoryImages],
) -> dict[str, bool]:
    """Roda todos os testes do manifesto sob cocotb/GHDL.

    Parameters
    ----------
    cfg : dict of {str: Any}
        O config mesclado do projeto; usa a seção sim dele.
    manifest : list of dict of {str: Any}
        Os testes do manifest.json. Cada um precisa de "name" e da
        imagem ("hex", ou "mif" quando sim.image é "mif"), mais "golden"
        num teste do tipo "memory".
    root : Path
        A raiz do projeto; as imagens das entradas e o vhdl_sources são
        resolvidos nela.
    build_dir : Path
        Diretório base dos artefatos do GHDL, com um subdiretório por
        perfil de simulação e, abaixo dele, um por teste.
    boot_memory_hex_path : Path, optional
        O .hex compilado da memória de boot compartilhada, exposto aos
        modelos de sim.parameters como `{boot_memory_hex_path}`.
    boot_memory_mif_path : Path, optional
        A mesma memória de boot como .mif (sim.image "mif"), exposta
        como `{boot_memory_mif_path}`.

    Returns
    -------
    dict of {str: bool}
        {nome_do_teste: passou}, na ordem do manifesto.
    """
    # sim.test_module é um caminho com pontos relativo à raiz (por
    # exemplo "tools.riscv_build.sim.test_c_program"): o subprocesso do
    # cocotb só o acha pelo sys.path deste processo, também quando o
    # riscv-tools roda como script de console instalado; sem isso o
    # import falha com "No module named 'tools'".
    sim_cfg = cfg["sim"]
    profile_build_dir = _profile_build_dir(build_dir, sim_cfg)
    extend_python_path(root, [".", *sim_cfg["python_path"]])
    suite = _Suite(
        cfg=cfg,
        root=root,
        profile_build_dir=profile_build_dir,
        inputs=sim_inputs(sim_cfg, root, profile_build_dir),
        boot_memories=boot_memories,
    )
    return {str(entry["name"]): suite.run_entry(entry) for entry in manifest}
