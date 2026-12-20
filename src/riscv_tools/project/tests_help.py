"""O passo a passo dos testes e de um programa próprio."""

from pathlib import Path
from typing import Any

from riscv_tools.memory_map import evaluate
from riscv_tools.project.manifest import Manifest

TESTS_URL = "https://github.com/insper-riscv/Tests.git"
HEADER_FILE = "rv32_platform.h"

_PT = """\
Rodar os testes e compilar um programa seu
(rode estes comandos na pasta do projeto, com ./rt)

1. Baixe o repositório Tests ao lado do Insper-RISC-V, na última versão
   que tem o submódulo Insper-RISC-V:
     git clone {url} Tests
     removal=$(git -C Tests log --first-parent -1 --format=%H \\
       --diff-filter=D -- Insper-RISC-V)
     [ -z "$removal" ] || git -C Tests checkout "$removal^1"
     git -C Tests submodule update --init --recursive

2. Aponte o Tests para a plataforma {name}. Ela precisa estar num commit
   do Insper-RISC-V; depois o submódulo do Tests passa a usá-lo:
     git -C {repo} add {platform} paths.yaml scripts/generate_sources.py
     git -C {repo} commit -m "feat: plataforma {name}"
     git -C Tests/Insper-RISC-V fetch ../../{repo} HEAD
     git -C Tests/Insper-RISC-V checkout FETCH_HEAD
     git -C Tests/Insper-RISC-V submodule update --init --recursive

3. Gere a configuração derivada e o cabeçalho do mapa:
     ./rt --root Tests platform sync --prefix Insper-RISC-V \\
       --source Insper-RISC-V/{platform}/config.yaml \\
       --output tools/riscv_build/config.platform-{name}.yaml
     cp -r Tests/tools/riscv_build/include-sdram \\
       Tests/tools/riscv_build/include-{name}
   e ajuste os endereços de Tests/tools/riscv_build/include-{name}/{header}
   para os desta plataforma:
{sed}
   Crie Tests/tools/riscv_build/config.{name}.yaml:
     extends: config.platform-{name}.yaml
     paths:
       include_dir: tools/riscv_build/include-{name}
       build_dir: build-{name}
       c_dir: c
       asm_dir: asm
   Depois de mudar o platform.yaml, rode de novo o generate-memory-map
   (na pasta Tests/Insper-RISC-V) e o platform sync: a configuração do
   Tests guarda uma cópia do pacote da plataforma.

4. Compile e rode os testes que já existem:
     ./rt --root Tests --config Tests/tools/riscv_build/config.{name}.yaml \\
       generate-header
     ./rt --root Tests --config Tests/tools/riscv_build/config.{name}.yaml \\
       compile --emit mif --only arithmetic-add,multiply
     ./rt project flash Tests/build-{name}/real/arithmetic-add.mif
     ./rt --root Tests --config Tests/tools/riscv_build/config.{name}.yaml \\
       run --skip-reconfigure --skip-recompile --only multiply

   O flash recompila a FPGA e embute um programa; o run troca os
   seguintes pela JTAG, sem recompilar.

5. Compile um programa seu: crie Tests/c/meu-programa/src.c
     #include <stdint.h>
     #include "rv32_test.h"
     int main(void) {{
         volatile uint32_t *p = (volatile uint32_t *)0x40000100;
         p[0] = 42;
         if (p[0] == 42) {{ RV32_PASS(); }}
         RV32_FAIL(1);
     }}
   e compile e rode como no passo 4, com --only meu-programa. A pasta
   c/<nome> com um src.c basta; não há nada a registrar.
"""

_EN = """\
Run the tests and compile a program of your own
(run these commands in the project folder, with ./rt)

1. Download the Tests repository next to Insper-RISC-V, at the last
   version that has the Insper-RISC-V submodule:
     git clone {url} Tests
     removal=$(git -C Tests log --first-parent -1 --format=%H \\
       --diff-filter=D -- Insper-RISC-V)
     [ -z "$removal" ] || git -C Tests checkout "$removal^1"
     git -C Tests submodule update --init --recursive

2. Point Tests at the platform {name}. It must be in a commit of
   Insper-RISC-V; then the submodule of Tests uses that commit:
     git -C {repo} add {platform} paths.yaml scripts/generate_sources.py
     git -C {repo} commit -m "feat: platform {name}"
     git -C Tests/Insper-RISC-V fetch ../../{repo} HEAD
     git -C Tests/Insper-RISC-V checkout FETCH_HEAD
     git -C Tests/Insper-RISC-V submodule update --init --recursive

3. Write the derived configuration and the header of the map:
     ./rt --root Tests platform sync --prefix Insper-RISC-V \\
       --source Insper-RISC-V/{platform}/config.yaml \\
       --output tools/riscv_build/config.platform-{name}.yaml
     cp -r Tests/tools/riscv_build/include-sdram \\
       Tests/tools/riscv_build/include-{name}
   and set the addresses in
   Tests/tools/riscv_build/include-{name}/{header} to this platform's:
{sed}
   Create Tests/tools/riscv_build/config.{name}.yaml:
     extends: config.platform-{name}.yaml
     paths:
       include_dir: tools/riscv_build/include-{name}
       build_dir: build-{name}
       c_dir: c
       asm_dir: asm
   After changing the platform.yaml, run the generate-memory-map again
   (in the Tests/Insper-RISC-V folder) and the platform sync: the
   configuration of Tests keeps a copy of the platform package.

4. Compile and run the tests that already exist:
     ./rt --root Tests --config Tests/tools/riscv_build/config.{name}.yaml \\
       generate-header
     ./rt --root Tests --config Tests/tools/riscv_build/config.{name}.yaml \\
       compile --emit mif --only arithmetic-add,multiply
     ./rt project flash Tests/build-{name}/real/arithmetic-add.mif
     ./rt --root Tests --config Tests/tools/riscv_build/config.{name}.yaml \\
       run --skip-reconfigure --skip-recompile --only multiply

   The flash recompiles the FPGA and embeds one program; the run swaps
   the following ones over JTAG, without recompiling.

5. Compile a program of your own: create Tests/c/my-program/src.c
     #include <stdint.h>
     #include "rv32_test.h"
     int main(void) {{
         volatile uint32_t *p = (volatile uint32_t *)0x40000100;
         p[0] = 42;
         if (p[0] == 42) {{ RV32_PASS(); }}
         RV32_FAIL(1);
     }}
   and compile and run it as in step 4, with --only my-program. A
   c/<name> folder with a src.c is enough; there is nothing to register.
"""


def _hex(value: int) -> str:
    """Escreve um endereço do jeito que o cabeçalho escreve.

    Parameters
    ----------
    value : int
        O endereço.

    Returns
    -------
    str
        Oito dígitos hexadecimais depois de `0x`.
    """
    return f"0x{value:08X}"


def header_values(platform: dict[str, Any]) -> dict[str, str]:
    """Calcula as constantes do cabeçalho que derivam do mapa.

    Parameters
    ----------
    platform : dict of {str: Any}
        O `platform.yaml`, interpretado.

    Returns
    -------
    dict of {str: str}
        O valor de cada constante que a plataforma define.
    """
    values: dict[str, str] = {}
    for region in platform["regions"]:
        if region.get("kind") == "ram":
            end = int(evaluate(region["base"])) + int(evaluate(region["size"]))
            values["RV_DATA_END"] = _hex(end)
    reserved = platform["reserved"]
    values["RV32_STDOUT_BASE"] = _hex(
        int(evaluate(reserved["stdout"]["base"]))
    )
    values["RV32_TOHOST"] = _hex(int(evaluate(reserved["tohost"]["base"])))
    for bank in platform.get("instr_banks", {}).get("banks", []):
        key = f"RV32_BANK_{bank['name']}"
        values[f"{key}_BASE"] = _hex(int(evaluate(bank["base"])))
        values[f"{key}_SIZE"] = _hex(int(evaluate(bank["size"])))
    return values


def header_sed(values: dict[str, str], header: str) -> str:
    """Escreve o comando `sed` que ajusta as constantes do cabeçalho.

    Parameters
    ----------
    values : dict of {str: str}
        O valor de cada constante.
    header : str
        Nome do arquivo de cabeçalho.

    Returns
    -------
    str
        Um comando de shell indentado.
    """
    lines = [
        f"       -e 's/^(#define {name} +)0x[0-9A-Fa-f]+/\\1{value}/' \\"
        for name, value in values.items()
    ]
    return "\n".join(["     sed -i -E \\", *lines, f"       {header}"])


def render_tests_help(
    language: str, manifest: Manifest, platform: dict[str, Any]
) -> str:
    """Escreve o passo a passo dos testes e de um programa próprio.

    Parameters
    ----------
    language : str
        `pt` ou `en`.
    manifest : Manifest
        O projeto.
    platform : dict of {str: Any}
        O `platform.yaml` do projeto, interpretado.

    Returns
    -------
    str
        O texto.
    """
    path = Path("Tests/tools/riscv_build") / f"include-{manifest.slug}"
    return (_PT if language == "pt" else _EN).format(
        url=TESTS_URL,
        name=manifest.slug,
        repo=manifest.repo,
        platform=manifest.platform,
        header=HEADER_FILE,
        sed=header_sed(header_values(platform), str(path / HEADER_FILE)),
    )
