"""Valida um documento IP-XACT contra a IEEE Std 1685-2022.

Os esquemas são os que a Accellera publica, empacotados sem alteração na
pasta `schemas` (ver o NOTICE dela), de modo que a validação não precisa
de rede.
"""

from functools import cache
from pathlib import Path

import xmlschema

SCHEMA_DIR = Path(__file__).parent / "schemas" / "1685-2022"


@cache
def load_schema() -> xmlschema.XMLSchema:
    """Carrega o esquema IP-XACT uma única vez.

    Returns
    -------
    xmlschema.XMLSchema
        O esquema montado de `index.xsd` e dos arquivos que ele inclui.
    """
    return xmlschema.XMLSchema(str(SCHEMA_DIR / "index.xsd"))


def schema_errors(path: Path) -> list[str]:
    """Lista o que um documento viola no esquema.

    Parameters
    ----------
    path : Path
        O arquivo XML.

    Returns
    -------
    list of str
        Uma linha por violação, vazia quando o documento é válido.
    """
    schema = load_schema()
    return [
        f"{path.name}: {error.path}: {error.reason}"
        for error in schema.iter_errors(str(path))
    ]
