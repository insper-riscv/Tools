"""Leitura de uma sub-tabela de um mapa lido de YAML.

Os arquivos YAML chegam como mapas de valores soltos. Este módulo
guarda, num só lugar, a leitura de uma chave que é uma tabela, para que
o código que a usa não repita o `cast` em cada ponto.
"""

from typing import Any, cast


def subdict(mapping: dict[str, Any], key: str) -> dict[str, Any]:
    """Lê a chave de um mapa como uma tabela.

    Parameters
    ----------
    mapping : dict of {str: Any}
        O mapa lido.
    key : str
        A chave.

    Returns
    -------
    dict of {str: Any}
        A tabela da chave; vazia quando a chave falta ou está vazia.
    """
    return cast("dict[str, Any]", mapping.get(key) or {})
