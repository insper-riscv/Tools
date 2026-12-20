"""O primeiro programa de um projeto novo.

O `compile` procura programas em `paths.c_dir` e `paths.asm_dir` do
config base, por isso um projeto que compila programas começa com um na
pasta de C. Ele usa só o `stdio` do projeto e, assim, roda em qualquer
alvo.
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
    """Escreve o primeiro programa de um espaço de trabalho.

    Parameters
    ----------
    workspace : Path
        Raiz do espaço de trabalho.

    Returns
    -------
    Path or None
        O arquivo escrito, ou None quando o espaço de trabalho já tem
        algo com o nome do programa.
    """
    if any((workspace / folder).exists() for folder in _TAKEN):
        return None
    path = workspace / STARTER_PROGRAM
    path.parent.mkdir(parents=True)
    path.write_text(_SOURCE, encoding="utf-8")
    return path
