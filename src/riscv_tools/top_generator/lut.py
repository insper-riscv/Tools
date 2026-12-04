"""Troca o armazenamento em blocos de um backend pela memória em lógica.

O resto do backend (modelo de latência, carregador, ligações) não muda:
só a instância que guarda o conteúdo passa a ser a `lut_ram` do Memory.
"""

import re

from riscv_tools.top_generator import backends

# MLAB só existe nas famílias que contam a lógica em ALM; nas outras a
# memória com escrita usa um registrador por bit.
MLAB_STYLE = "MLAB, no_rw_check"
REGISTER_STYLE = "logic"


def ram_style(has_mlab: bool) -> str:
    """Escolhe o estilo da RAM em lógica da família.

    Parameters
    ----------
    has_mlab : bool
        A família tem MLAB.

    Returns
    -------
    str
        O generic `ram_style` da `lut_ram`.
    """
    return MLAB_STYLE if has_mlab else REGISTER_STYLE


def swap(body: str, label: str, name: str, **fields: object) -> str:
    """Troca a instância de rótulo `label` pelo modelo `name`.

    Parameters
    ----------
    body : str
        O corpo do backend.
    label : str
        O rótulo da instância do armazenamento em blocos.
    name : str
        O modelo da memória em lógica.
    **fields : object
        O que o modelo preenche.

    Returns
    -------
    str
        O corpo com a instância trocada.

    Raises
    ------
    ValueError
        Se o corpo não tem uma instância com o rótulo.
    """
    instance = re.compile(
        rf"^\t{re.escape(label)} : entity work\..*?\n\t\t\);\n",
        re.MULTILINE | re.DOTALL,
    )
    text = backends.template(name).format(**fields)
    swapped, count = instance.subn(lambda _: text, body)
    if count != 1:
        raise ValueError(f"backend without the instance {label}")
    return swapped
