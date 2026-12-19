"""O estado que o decodificador repete do codificador.

A pilha de retorno, o preditor de desvios e o cache de destinos.
"""

from riscv_tools.etrace.parameters import EncoderParameters


class ReturnStack:
    """A pilha de endereços de retorno do retorno implícito.

    Parameters
    ----------
    found : EncoderParameters
        Os tamanhos; sem pilha nem contador ela fica vazia.
    """

    def __init__(self, found: EncoderParameters) -> None:
        size = found.return_stack_size or found.call_counter_size
        self._depth = (1 << size) if found.implicit_return and size else 0
        # Chamadas recursivas contadas na mesma entrada.
        self._repeat = (
            (1 << found.call_counter_size) - 1
            if found.return_stack_size
            else 0
        )
        self._entries: list[tuple[int, int]] = []

    def __len__(self) -> int:
        """Diz quantas entradas há."""
        return len(self._entries)

    def clear(self) -> None:
        """Esvazia a pilha."""
        self._entries.clear()

    def push(self, link: int) -> None:
        """Empilha o endereço de retorno de uma chamada.

        Parameters
        ----------
        link : int
            A instrução seguinte à chamada.
        """
        if not self._depth:
            return
        if self._entries:
            top, count = self._entries[-1]
            if top == link and count < self._repeat:
                self._entries[-1] = (top, count + 1)
                return
        if len(self._entries) == self._depth:
            del self._entries[0]
        self._entries.append((link, 0))

    def pop(self) -> int:
        """Tira o endereço de retorno do topo.

        Returns
        -------
        int
            O endereço.
        """
        link, count = self._entries[-1]
        if count:
            self._entries[-1] = (link, count - 1)
        else:
            self._entries.pop()
        return link


class Predictor:
    """O preditor de desvios de 2 bits por entrada.

    Parameters
    ----------
    found : EncoderParameters
        `bpred_size` e o bit menos significativo do endereço.
    """

    def __init__(self, found: EncoderParameters) -> None:
        self._mask = (1 << found.bpred_size) - 1
        self._lsb = found.address_lsb
        # (próxima previsão, último resultado) por índice; o que não
        # está aqui vale o estado inicial.
        self._entries: dict[int, tuple[bool, bool]] = {}

    def clear(self) -> None:
        """Volta ao estado inicial."""
        self._entries.clear()

    def _entry(self, address: int) -> tuple[int, tuple[bool, bool]]:
        """Acha a entrada de um endereço."""
        index = (address >> self._lsb) & self._mask
        return index, self._entries.get(index, (False, True))

    def predict(self, address: int) -> bool:
        """Prevê se o desvio é tomado.

        Parameters
        ----------
        address : int
            O endereço do desvio.

        Returns
        -------
        bool
            A previsão.
        """
        return self._entry(address)[1][0]

    def update(self, address: int, taken: bool) -> None:
        """Registra o resultado de um desvio.

        A previsão só muda depois de dois erros seguidos.

        Parameters
        ----------
        address : int
            O endereço do desvio.
        taken : bool
            Se foi tomado.
        """
        index, (next_outcome, last) = self._entry(address)
        if next_outcome != last:
            next_outcome = taken
        self._entries[index] = (next_outcome, taken)


class TargetCache:
    """O cache de destinos de salto.

    Parameters
    ----------
    found : EncoderParameters
        `cache_size` e o bit menos significativo do endereço.
    """

    def __init__(self, found: EncoderParameters) -> None:
        self._mask = (1 << found.cache_size) - 1
        self._lsb = found.address_lsb
        self._enabled = found.jump_target_cache
        self._entries: dict[int, int] = {}

    def clear(self) -> None:
        """Invalida todas as entradas."""
        self._entries.clear()

    def index(self, address: int) -> int:
        """Dá o índice de um endereço.

        Parameters
        ----------
        address : int
            O destino.

        Returns
        -------
        int
            O índice.
        """
        return (address >> self._lsb) & self._mask

    def update(self, address: int) -> None:
        """Guarda um destino.

        Parameters
        ----------
        address : int
            O destino.
        """
        if self._enabled:
            self._entries[self.index(address)] = address

    def lookup(self, index: int) -> int:
        """Dá o destino de um índice.

        Parameters
        ----------
        index : int
            O índice do pacote.

        Returns
        -------
        int
            O destino.

        Raises
        ------
        ValueError
            O índice ainda não foi preenchido.
        """
        if index not in self._entries:
            raise ValueError(f"jump target cache index {index} is empty")
        return self._entries[index]
