"""Os erros da identificação de placas, um por caso do plano."""


class BoardError(Exception):
    """Uma placa não pôde ser identificada, escolhida ou travada.

    Attributes
    ----------
    case : int or None
        O número do caso de ambiguidade do plano de identificação (1 a
        9) que o erro relata, ou None.
    """

    def __init__(self, message: str, case: int | None = None) -> None:
        super().__init__(message)
        self.case = case


class BoardBusyError(BoardError):
    """A trava da placa está com outro processo.

    É o caso 9 do plano de identificação.

    Parameters
    ----------
    message : str
        O arquivo de trava e o dono que ele registra.
    """

    def __init__(self, message: str) -> None:
        super().__init__(message, case=9)
