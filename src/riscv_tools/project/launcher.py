"""O script que roda o `riscv-tools` com o Quartus do computador."""

import stat
from pathlib import Path

from riscv_tools.quartus_root import DEFAULT_ROOT, DEFAULT_VERSION

LAUNCHER_FILE = "rt"
IMAGE = "ghcr.io/insper-riscv/dev_tools:latest"

_SCRIPT = f"""\
#!/bin/sh
# Roda o riscv-tools na imagem dev_tools com o Quartus e o servidor JTAG
# do computador. Uso: ./rt project build
set -eu
QUARTUS_ROOT="${{QUARTUS_ROOT:-{DEFAULT_ROOT}}}"
QUARTUS_VERSION="${{QUARTUS_VERSION:-{DEFAULT_VERSION}}}"
QUARTUS_BIN="$QUARTUS_ROOT/$QUARTUS_VERSION/quartus/bin"
IMAGE="${{RISCV_TOOLS_IMAGE:-{IMAGE}}}"
HERE="$(cd "$(dirname "$0")" && pwd)"
# O jtagconfig do computador inicia o jtagd, que o contêiner alcança pela
# rede do computador; sem ele o contêiner não enxerga o USB-Blaster.
if [ -x "$QUARTUS_BIN/jtagconfig" ]; then
    "$QUARTUS_BIN/jtagconfig" >/dev/null 2>&1 || true
fi
# A trava da placa é um arquivo em /tmp com o nome do computador; o
# contêiner usa o /tmp e o nome do computador para pegar a mesma trava de
# quem usa a placa por fora (a CI e os outros usuários).
RISCV_TOOLS_HOST="${{RISCV_TOOLS_HOST:-$(hostname -s)}}"
export QUARTUS_ROOT QUARTUS_VERSION QUARTUS_BIN RISCV_TOOLS_HOST
# O HOME do contêiner é uma pasta só do usuário: no /tmp, compartilhado,
# outro usuário poderia criá-la antes.
RT_HOME="${{XDG_CACHE_HOME:-$HOME/.cache}}/riscv-tools/home"
mkdir -p "$RT_HOME"
chmod 700 "$RT_HOME"
exec docker run --rm --network host --userns=host \\
    --security-opt=no-new-privileges --cap-drop all \\
    --user "$(id -u):$(id -g)" -v "$RT_HOME":/home/rt -e HOME=/home/rt \\
    -e QUARTUS_ROOT -e QUARTUS_VERSION -e QUARTUS_BIN -e RISCV_TOOLS_HOST \\
    -v /tmp:/tmp \\
    -v "$HERE":/w -w /w \\
    -v "$QUARTUS_ROOT":"$QUARTUS_ROOT":ro \\
    "$IMAGE" sh -c \\
    'export PATH="$QUARTUS_BIN:$PATH"; exec riscv-tools "$@"' \\
    riscv-tools "$@"
"""


def write_launcher(project: Path) -> Path:
    """Grava o script lançador em uma pasta de projeto.

    Parameters
    ----------
    project : Path
        A pasta do projeto.

    Returns
    -------
    Path
        O script, executável pelo dono e legível por todos.
    """
    path = project / LAUNCHER_FILE
    path.write_text(_SCRIPT)
    path.chmod(
        stat.S_IRWXU
        | stat.S_IRGRP
        | stat.S_IXGRP
        | stat.S_IROTH
        | stat.S_IXOTH
    )
    return path
