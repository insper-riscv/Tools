"""Escreve o backend da única memória de dados, quando emulada.

Com `fetch`, a porta de instruções de memória de dados do SoC divide o
bloco com a de dados por um `ram_port_arbiter`, como nas várias memórias
de dados.
"""

from typing import Any

from riscv_tools.top_generator import backends, lut
from riscv_tools.top_generator.spec import TopSpec

# O comentário que abre a porta de instruções sem resposta no backend.
_IDLE = (
    "\n\t-- A busca de instrução na memória de dados emulada não tem backend"
)


def backend(spec: TopSpec, fields: dict[str, Any]) -> tuple[list[str], str]:
    """Escreve o backend emulado da memória de dados.

    Parameters
    ----------
    spec : TopSpec
        O topo.
    fields : dict of {str: Any}
        O `memory.ram` da plataforma.

    Returns
    -------
    tuple of (list of str, str)
        Os sinais e o corpo. Com `fetch`, o bloco fica na face `cm_`,
        depois do árbitro das duas portas.
    """
    latency: dict[str, Any] = fields.get("latency") or {}
    body = backends.template("ram_body").format(
        latency=latency.get("first", 0)
    )
    if fields.get("storage") == "lut":
        style = lut.ram_style(spec.has_mlab)
        body = lut.swap(body, "ram_store_inst", "lut_ram_store", style=style)
    signals = backends.template("ram_signals").rstrip().split("\n")
    if not fields.get("fetch"):
        return signals, body
    chip = body.split(_IDLE, maxsplit=1)[0].replace("=> rd_", "=> cm_")
    arbiter = backends.template("ram_fetch")
    face = backends.template("ram_fetch_signals").rstrip().split("\n")
    return [*signals, *face], f"{arbiter}\n{chip}"
