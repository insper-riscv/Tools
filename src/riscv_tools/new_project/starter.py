"""The first program of a new project.

`compile` looks for programs under `paths.c_dir` and `paths.asm_dir` of
the base config, so a project that compiles programs starts with one in
the C folder. It only uses the `stdio` of the project, which makes it
run on every target.
"""

from pathlib import Path

STARTER_NAME = "ola"
STARTER_PROGRAM = f"tests/c/{STARTER_NAME}/src.c"
# Um nome de teste é único entre as duas pastas.
_TAKEN = (f"tests/c/{STARTER_NAME}", f"tests/asm/{STARTER_NAME}")

_SOURCE = """\
/* Programa inicial do projeto, criado pelo riscv-tools new-project.
 *
 * Imprime pelo stdio do projeto e termina: main retornando 0 aprova o
 * teste, e outro valor o reprova.
 */
#include <stdio.h>

int main(void)
{
    puts("Ola, RISC-V!");
    return 0;
}
"""


def write_starter(workspace: Path) -> Path | None:
    """Write the first program of a workspace.

    Parameters
    ----------
    workspace : Path
        Root of the workspace.

    Returns
    -------
    Path or None
        The file that was written, or None when the workspace already
        has something under the name of the program.
    """
    if any((workspace / folder).exists() for folder in _TAKEN):
        return None
    path = workspace / STARTER_PROGRAM
    path.parent.mkdir(parents=True)
    path.write_text(_SOURCE, encoding="utf-8")
    return path
