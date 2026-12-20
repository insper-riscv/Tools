"""O resultado de uma regra e os auxiliares da mensagem dele."""

from dataclasses import dataclass

ERROR = "E"
WARNING = "W"


@dataclass(frozen=True)
class Finding:
    """Uma mensagem do validador.

    Parameters
    ----------
    rule : str
        A regra que a gerou (`V1` a `V22`, ou `schema`).
    level : str
        `E` para erro, `W` para aviso.
    text : str
        A mensagem sem o nível.
    """

    rule: str
    level: str
    text: str

    def __str__(self) -> str:
        """Formata o achado como o plano o escreve.

        Returns
        -------
        str
            O nível, um espaço e a mensagem.
        """
        return f"{self.level} {self.text}"


def error(rule: str, text: str) -> Finding:
    """Cria um erro.

    Parameters
    ----------
    rule : str
        A regra.
    text : str
        A mensagem.

    Returns
    -------
    Finding
        O erro.
    """
    return Finding(rule, ERROR, text)


def warning(rule: str, text: str) -> Finding:
    """Cria um aviso.

    Parameters
    ----------
    rule : str
        A regra.
    text : str
        A mensagem.

    Returns
    -------
    Finding
        O aviso.
    """
    return Finding(rule, WARNING, text)


def size_text(value: int) -> str:
    """Escreve uma contagem de bytes como os arquivos de plataforma.

    Parameters
    ----------
    value : int
        Os bytes.

    Returns
    -------
    str
        `128M`, `64K` ou o número puro quando nenhuma unidade divide.
    """
    for unit, factor in (("G", 1 << 30), ("M", 1 << 20), ("K", 1 << 10)):
        if value >= factor and value % factor == 0:
            return f"{value // factor}{unit}"
    return str(value)


def mhz_text(value: float) -> str:
    """Escreve uma frequência sem ponto decimal inútil.

    Parameters
    ----------
    value : float
        A frequência em MHz.

    Returns
    -------
    str
        `143` para 143.0 e `33.3` para 33.3.
    """
    return str(int(value)) if value == int(value) else str(value)
