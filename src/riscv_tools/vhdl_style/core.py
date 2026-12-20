"""Confere os arquivos VHDL de um repositório contra o guia de estilo.

`check_vhdl_style` é um atalho para o VSG: roda-o com a configuração e
as regras locais do projeto sobre os arquivos que `vhdl_files` lista e
devolve o que o VSG relata.
"""

from pathlib import Path

from riscv_tools.vhdl_style.runner import run_vsg


def check_vhdl_style(root: Path, full: bool = False) -> list[str]:
    """Roda o VSG sobre os arquivos VHDL de um repositório.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    full : bool, optional
        True para aplicar todas as regras do `vsg.yaml`, False para as
        regras que o gate do CI exige hoje; por padrão False.

    Returns
    -------
    list of str
        Uma linha para cada violação, como o formato `syntastic` do VSG
        a imprime; vazio quando todos os arquivos estão conformes.
    """
    status, output = run_vsg(root, full, "syntastic")
    lines = [line for line in output.splitlines() if line.strip()]
    if status and not lines:
        lines = ["vsg failed without output"]
    return lines
