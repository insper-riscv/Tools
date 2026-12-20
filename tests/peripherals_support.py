"""Montagem do catálogo e das plataformas de periféricos externos."""

import shutil
from pathlib import Path

from multifpga_support import BOARDS, CHIPS

from riscv_tools.board_generate import GenerateRequest

FIXTURES = Path(__file__).parent / "fixtures" / "peripherals"
EXAMPLES = sorted(p.stem for p in (FIXTURES / "platforms").glob("*.yaml"))
# Cada exemplo tem entidade no `Peripherals`, e o topo o gera.
GENERATED = list(EXAMPLES)


def catalog(tmp_path: Path) -> Path:
    """Copia o catálogo das fixtures e acrescenta a placa de exemplo.

    Parameters
    ----------
    tmp_path : Path
        Uma pasta vazia.

    Returns
    -------
    Path
        A pasta `boards`, com as placas das fixtures multi-FPGA, a placa
        de exemplo com os papéis de barramento de todos os tipos e os
        modos de vídeo.
    """
    boards = tmp_path / "boards"
    shutil.copytree(BOARDS, boards)
    shutil.copytree(FIXTURES / "boards" / "example", boards / "example")
    shutil.copy(FIXTURES / "boards" / "video-modes.yaml", boards)
    shutil.copytree(CHIPS, tmp_path / "Memory" / "chips")
    return boards


def request(tmp_path: Path, kind: str) -> GenerateRequest:
    """Prepara a geração da plataforma de exemplo de um tipo.

    Parameters
    ----------
    tmp_path : Path
        Uma pasta vazia.
    kind : str
        O exemplo (`ps2`, `adc`, `sd_spi`).

    Returns
    -------
    GenerateRequest
        O pedido, com o catálogo e os chips das fixtures.
    """
    target = tmp_path / "platform.yaml"
    shutil.copy(FIXTURES / "platforms" / f"{kind}.yaml", target)
    return GenerateRequest(
        target, None, catalog(tmp_path), CHIPS, accept_inferred=True
    )
