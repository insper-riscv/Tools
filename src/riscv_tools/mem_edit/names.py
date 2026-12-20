"""Acha instâncias do In-System Memory Content Editor pelo nome.

O índice de uma instância muda sempre que o design ganha ou perde uma
memória com ENABLE_RUNTIME_MOD, enquanto o INSTANCE_NAME do IP
permanece. A configuração nomeia as memórias (quartus.instr_mem_names e
quartus.data_mem_name) e este módulo converte os nomes nos índices da
placa que está programada agora. A placa é listada uma vez por link e a
listagem é mantida até a placa ser programada de novo.
"""

from dataclasses import dataclass
from typing import Any

from riscv_tools.jtag import JtagLink, run_tcl

# O editor guarda só os primeiros caracteres de um INSTANCE_NAME, então
# um nome listado com essa exata quantidade pode começar um maior.
NAME_LIMIT = 4

# Campos de uma linha MEM antes do nome (MEM, índice, profundidade,
# largura, modo e tipo).
_MEM_FIELDS = 6


class MemNameError(LookupError):
    """Um nome de memória configurado sem instância usável na placa."""


@dataclass(frozen=True)
class MemInstance:
    """Uma instância de memória editável da placa programada.

    Attributes
    ----------
    index : int
        O índice de instância que os comandos do editor recebem.
    depth : int
        Número de palavras.
    width : int
        Largura de uma palavra, em bits.
    name : str
        O nome como o editor o lista, vazio para instância sem nome.
    """

    index: int
    depth: int
    width: int
    name: str


_LISTINGS: dict[JtagLink, list[MemInstance]] = {}


def parse_listing(text: str) -> list[MemInstance]:
    """Lê a saída do list_mems.tcl.

    Parameters
    ----------
    text : str
        A saída padrão do script, com linhas MEM e uma linha COUNT. As
        outras linhas são ignoradas.

    Returns
    -------
    list of MemInstance
        As instâncias, na ordem listada.

    Raises
    ------
    RuntimeError
        A saída não tem linha COUNT, ou o COUNT não bate com as linhas
        MEM, de modo que a listagem está incompleta.
    """
    found: list[MemInstance] = []
    count: int | None = None
    for line in text.splitlines():
        fields = line.split(None, _MEM_FIELDS)
        if line.startswith("COUNT="):
            count = int(line.split("=", 1)[1])
        elif len(fields) >= _MEM_FIELDS and fields[0] == "MEM":
            name = (
                fields[_MEM_FIELDS].strip()
                if len(fields) > _MEM_FIELDS
                else ""
            )
            found.append(
                MemInstance(
                    int(fields[1]), int(fields[2]), int(fields[3]), name
                )
            )
    if count is None or count != len(found):
        raise RuntimeError(
            f"list_mems.tcl produced an incomplete listing:\n{text}"
        )
    return found


def instances(link: JtagLink) -> list[MemInstance]:
    """Lista as instâncias de memória editáveis da placa programada.

    A placa é consultada uma vez por link, e as chamadas seguintes
    devolvem a mesma listagem até invalidate() rodar.

    Parameters
    ----------
    link : JtagLink
        Qual cabo/chip JTAG listar.

    Returns
    -------
    list of MemInstance
        As instâncias, na ordem dos índices.
    """
    if link not in _LISTINGS:
        _LISTINGS[link] = parse_listing(run_tcl(link, "list_mems.tcl").stdout)
    return _LISTINGS[link]


def invalidate() -> None:
    """Esquece as listagens, pois a placa será programada de novo."""
    _LISTINGS.clear()


def describe(found: list[MemInstance]) -> str:
    """Descreve as instâncias para uma mensagem de erro.

    Parameters
    ----------
    found : list of MemInstance
        As instâncias da placa.

    Returns
    -------
    str
        Uma entrada por instância, com o nome e o índice, ou um aviso de
        que a placa não tem nenhuma.
    """
    if not found:
        return "the board has no editable memory instances"
    return "the board has " + ", ".join(
        f"{inst.name or '(no name)'} (index {inst.index}, "
        f"{inst.depth}x{inst.width})"
        for inst in found
    )


def _matches(listed: str, wanted: str) -> bool:
    """Diz se o nome listado é o desejado."""
    if listed == wanted:
        return True
    return len(listed) >= NAME_LIMIT and wanted.startswith(listed)


def find(found: list[MemInstance], wanted: str) -> list[MemInstance]:
    """Escolhe as instâncias que têm um nome.

    Parameters
    ----------
    found : list of MemInstance
        As instâncias da placa.
    wanted : str
        O INSTANCE_NAME do IP.

    Returns
    -------
    list of MemInstance
        Toda instância listada com esse nome. O editor corta nomes
        longos, por isso um nome listado com o tamanho máximo também
        corresponde a um nome desejado maior que começa com ele.

    Raises
    ------
    MemNameError
        Nenhuma instância tem o nome, e a mensagem lista as instâncias.
    """
    chosen = [inst for inst in found if _matches(inst.name, wanted)]
    if not chosen:
        raise MemNameError(
            f"no memory instance named {wanted!r}: {describe(found)}"
        )
    return chosen


def _as_names(value: Any) -> list[str]:
    """Transforma o nome ou a lista configurada em lista de nomes."""
    if isinstance(value, str):
        return [value]
    return [str(name) for name in value]


def rom_instances(link: JtagLink, cfg: dict[str, Any]) -> list[int]:
    """Obtém os índices das memórias de instrução a escrever.

    Parameters
    ----------
    link : JtagLink
        Qual cabo/chip JTAG listar, quando há nomes configurados.
    cfg : dict of {str: Any}
        A configuração mesclada do projeto. quartus.instr_mem_names tem
        prioridade sobre quartus.instr_mem_instances quando os dois
        estão definidos.

    Returns
    -------
    list of int
        Os índices, na ordem dos nomes, sem repetições. Um nome que o
        editor listou cortado (por exemplo, a memória de instrução e a
        FLASH_MEM ambas como FLAS) representa toda instância com esse
        começo. Elas guardam a mesma imagem, então todas são escritas.

    Raises
    ------
    MemNameError
        Um nome configurado não está na placa.
    """
    quartus = cfg["quartus"]
    names = quartus.get("instr_mem_names")
    if not names:
        return list(quartus["instr_mem_instances"])
    found = instances(link)
    indices: list[int] = []
    for name in _as_names(names):
        indices += [
            i.index for i in find(found, name) if i.index not in indices
        ]
    return indices


def ram_instance(link: JtagLink, cfg: dict[str, Any]) -> int:
    """Obtém o índice da instância da memória de dados.

    Parameters
    ----------
    link : JtagLink
        Qual cabo/chip JTAG listar, quando há um nome configurado.
    cfg : dict of {str: Any}
        A configuração mesclada do projeto. quartus.data_mem_name tem
        prioridade sobre quartus.data_mem_instance quando os dois estão
        definidos.

    Returns
    -------
    int
        O índice da instância.

    Raises
    ------
    MemNameError
        O nome não está na placa, ou mais de uma instância o tem, de
        modo que não dá para distinguir a memória de dados.
    """
    quartus = cfg["quartus"]
    name = quartus.get("data_mem_name")
    if not name:
        return int(quartus["data_mem_instance"])
    found = instances(link)
    chosen = find(found, str(name))
    if len(chosen) > 1:
        raise MemNameError(
            f"the name {name!r} fits {len(chosen)} instances, "
            f"{describe(chosen)}; the editor keeps only the first "
            f"{NAME_LIMIT} characters of a name, so give the data memory "
            "a name "
            "that differs from the others in them"
        )
    return chosen[0].index
