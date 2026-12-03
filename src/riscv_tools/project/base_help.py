"""The how-to for a program in a project built on the Platform base."""

from typing import Any

from riscv_tools.project.manifest import Manifest

PROGRAM = {"pt": "meu-programa", "en": "my-program"}

_PROGRAM_PT = """\
Compilar e rodar um programa seu

1. Crie {repo}/tests/c/{program}/src.c
     #include <stdio.h>
     int main(void) {{
         printf("ola\\n");
         return 0;
     }}
   A pasta com um src.c basta; não há nada a registrar.
"""

_PROGRAM_EN = """\
Compile and run a program of your own

1. Create {repo}/tests/c/{program}/src.c
     #include <stdio.h>
     int main(void) {{
         printf("hello\\n");
         return 0;
     }}
   A folder with a src.c is enough; there is nothing to register.
"""

_BOARD_PT = """\
2. Na pasta do projeto, compile e confira no Spike, sem placa:
     ./rt --root {repo} --config {config} compile --emit mif --only {program}
     ./rt --root {repo} --config {config} spike-run --only {program}

3. Compile a FPGA e grave a placa com o programa embutido:
     ./rt project build
     ./rt project flash {repo}/build/real/{program}.mif

4. Com a placa já gravada, carregue o programa pela JTAG e confira o
   resultado dele, sem compilar a FPGA de novo:
     ./rt --root {repo} --config {config} run --skip-reconfigure \
--skip-recompile --only {program}

5. Um programa que fica imprimindo pode ser acompanhado ao vivo. O que
   ele escreve antes de o console conectar não aparece:
     ./rt --root {repo} --config {config} console
"""

_BOARD_EN = """\
2. In the project folder, compile and check on Spike, without a board:
     ./rt --root {repo} --config {config} compile --emit mif --only {program}
     ./rt --root {repo} --config {config} spike-run --only {program}

3. Build the FPGA and program the board with the program embedded:
     ./rt project build
     ./rt project flash {repo}/build/real/{program}.mif

4. With the board already programmed, load the program over JTAG and
   check its result, without building the FPGA again:
     ./rt --root {repo} --config {config} run --skip-reconfigure \
--skip-recompile --only {program}

5. A program that keeps printing can be followed live. What it writes
   before the console connects does not show:
     ./rt --root {repo} --config {config} console
"""

_SIMULATION_PT = """\
2. Na pasta {repo}, compile, simule o VHDL e confira no Spike:
     riscv-tools --config {config} compile --emit hex --only {program}
     riscv-tools --config {config} sim --only {program}
     riscv-tools --config {config} compile --emit mif --only {program}
     riscv-tools --config {config} spike-run --only {program}
"""

_SIMULATION_EN = """\
2. In the folder {repo}, compile, simulate the VHDL and check on Spike:
     riscv-tools --config {config} compile --emit hex --only {program}
     riscv-tools --config {config} sim --only {program}
     riscv-tools --config {config} compile --emit mif --only {program}
     riscv-tools --config {config} spike-run --only {program}
"""

_ASIC_PT = """\
2. Na pasta {repo}, compile e simule o VHDL:
     riscv-tools --config {config} compile --emit mif --only {program}
     riscv-tools --config {config} sim --only {program}

3. Confira a netlist:
     riscv-tools --root . asic check --platform {platform}/platform.yaml
"""

_ASIC_EN = """\
2. In the folder {repo}, compile and simulate the VHDL:
     riscv-tools --config {config} compile --emit mif --only {program}
     riscv-tools --config {config} sim --only {program}

3. Check the netlist:
     riscv-tools --root . asic check --platform {platform}/platform.yaml
"""

_STEPS = {
    "fpga": {"pt": _BOARD_PT, "en": _BOARD_EN},
    "simulation": {"pt": _SIMULATION_PT, "en": _SIMULATION_EN},
    "asic": {"pt": _ASIC_PT, "en": _ASIC_EN},
}


def render_base_help(
    language: str, manifest: Manifest, platform: dict[str, Any]
) -> str:
    """Write the how-to for a program, for the target of the platform.

    Parameters
    ----------
    language : str
        `pt` or `en`.
    manifest : Manifest
        The project.
    platform : dict of {str: Any}
        The `platform.yaml` of the project, parsed; without a `target`
        it is a board.

    Returns
    -------
    str
        The text.
    """
    lang = "pt" if language == "pt" else "en"
    intro = _PROGRAM_PT if lang == "pt" else _PROGRAM_EN
    target = str(platform.get("target", "fpga"))
    steps = _STEPS[target][lang]
    # O `--config` vale a partir da pasta atual, e só os passos da placa
    # rodam na pasta do projeto.
    config = manifest.config_path()
    if target == "fpga":
        config = f"{manifest.repo}/{config}"
    return f"{intro}\n{steps}".format(
        repo=manifest.repo,
        config=config,
        platform=manifest.platform,
        program=PROGRAM[lang],
    )
