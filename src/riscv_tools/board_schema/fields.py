"""Lê os campos de um mapeamento YAML conferindo os tipos.

Todo esquema do catálogo de placas (placa, família, chip, pinos e os
campos novos da plataforma) lê seu mapeamento por `Section`, para que um
tipo errado, um campo ausente ou uma chave escrita errada sejam relatados
do mesmo jeito em toda parte, todos juntos, com o caminho pontuado do
campo.
"""

from collections.abc import Callable
from typing import Any, cast


class SchemaError(ValueError):
    """Um arquivo cujo conteúdo não segue o esquema.

    Parameters
    ----------
    problems : list of str
        Uma linha por problema, cada uma começando com o caminho
        pontuado.
    """

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


def _is_int(value: Any) -> bool:
    """Diz se um valor é um inteiro e não um booleano.

    Parameters
    ----------
    value : Any
        O valor lido.

    Returns
    -------
    bool
        True para um `int` que não é `bool`.
    """
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    """Diz se um valor é um inteiro ou um float, e não um booleano.

    Parameters
    ----------
    value : Any
        O valor lido.

    Returns
    -------
    bool
        True para um número.
    """
    return _is_int(value) or isinstance(value, float)


_KINDS: dict[str, tuple[str, Callable[[Any], bool]]] = {
    "text": ("a string", lambda v: isinstance(v, str)),
    "int": ("an integer", _is_int),
    "number": ("a number", _is_number),
    "flag": ("true or false", lambda v: isinstance(v, bool)),
    "map": ("a mapping", lambda v: isinstance(v, dict)),
    "list": ("a list", lambda v: isinstance(v, list)),
}


class Section:
    """Um mapeamento lido campo a campo, juntando o que está errado.

    Parameters
    ----------
    label : str
        O caminho pontuado do mapeamento, para as mensagens.
    raw : Any
        O valor lido. Um valor que não é mapeamento é relatado e lido
        como um vazio.
    problems : list of str
        Recebe uma linha para cada problema achado por esta seção e pelas
        seções tiradas dela.
    """

    def __init__(self, label: str, raw: Any, problems: list[str]) -> None:
        self.label = label
        self.problems = problems
        self.seen: set[str] = set()
        if isinstance(raw, dict):
            self.raw = cast("dict[str, Any]", raw)
        else:
            problems.append(f"{label} must be a mapping")
            self.raw = {}

    def fail(self, key: str, detail: str) -> None:
        """Relata um problema de um campo.

        Parameters
        ----------
        key : str
            O campo.
        detail : str
            O que há de errado nele.
        """
        self.problems.append(f"{self.label}.{key} {detail}")

    def _read(
        self, key: str, kind: str, required: bool, nullable: bool
    ) -> Any:
        """Lê um campo e confere o tipo.

        Parameters
        ----------
        key : str
            O campo.
        kind : str
            Uma chave da tabela de tipos.
        required : bool
            Se a falta do campo é um problema.
        nullable : bool
            Se um `null` explícito é um valor válido.

        Returns
        -------
        Any
            O valor; None quando falta, é nulo ou tem o tipo errado (os
            dois últimos depois de relatados).
        """
        self.seen.add(key)
        if key not in self.raw:
            if required:
                self.fail(key, "is required")
            return None
        value = self.raw[key]
        if value is None:
            if not nullable:
                self.fail(key, "must not be null")
            return None
        name, accepts = _KINDS[kind]
        if accepts(value):
            return value
        self.fail(key, f"must be {name}")
        return None

    def text(
        self,
        key: str,
        *,
        required: bool = True,
        nullable: bool = False,
        choices: tuple[str, ...] = (),
    ) -> str | None:
        """Lê um campo de texto, opcionalmente de um conjunto fixo.

        Parameters
        ----------
        key : str
            O campo.
        required : bool, optional
            Se a falta do campo é um problema.
        nullable : bool, optional
            Se `null` é válido.
        choices : tuple of str, optional
            Os valores aceitos; qualquer texto quando vazio.

        Returns
        -------
        str or None
            O valor, None quando ausente ou inválido.
        """
        value = cast("str | None", self._read(key, "text", required, nullable))
        if value is not None and choices and value not in choices:
            self.fail(key, f"must be one of {', '.join(choices)}")
            return None
        return value

    def integer(
        self,
        key: str,
        *,
        required: bool = True,
        nullable: bool = False,
        minimum: int | None = None,
    ) -> int | None:
        """Lê um campo inteiro.

        Parameters
        ----------
        key : str
            O campo.
        required : bool, optional
            Se a falta do campo é um problema.
        nullable : bool, optional
            Se `null` é válido.
        minimum : int, optional
            O menor valor aceito.

        Returns
        -------
        int or None
            O valor, None quando ausente ou inválido.
        """
        value = cast("int | None", self._read(key, "int", required, nullable))
        if value is not None and minimum is not None and value < minimum:
            self.fail(key, f"must be at least {minimum}")
            return None
        return value

    def number(
        self,
        key: str,
        *,
        required: bool = True,
        nullable: bool = False,
        minimum: float | None = None,
    ) -> float | None:
        """Lê um campo inteiro ou float.

        Parameters
        ----------
        key : str
            O campo.
        required : bool, optional
            Se a falta do campo é um problema.
        nullable : bool, optional
            Se `null` é válido.
        minimum : float, optional
            O menor valor aceito.

        Returns
        -------
        float or None
            O valor, None quando ausente ou inválido.
        """
        value = cast(
            "float | None", self._read(key, "number", required, nullable)
        )
        if value is not None and minimum is not None and value < minimum:
            self.fail(key, f"must be at least {minimum}")
            return None
        return value

    def flag(
        self, key: str, *, required: bool = True, default: bool = False
    ) -> bool:
        """Lê um campo booleano.

        Parameters
        ----------
        key : str
            O campo.
        required : bool, optional
            Se a falta do campo é um problema.
        default : bool, optional
            O valor quando o campo falta ou é inválido.

        Returns
        -------
        bool
            O valor, ou o padrão.
        """
        value = cast("bool | None", self._read(key, "flag", required, False))
        return default if value is None else value

    def section(
        self, key: str, *, required: bool = True, nullable: bool = False
    ) -> Section | None:
        """Lê um mapeamento aninhado como uma seção própria.

        Parameters
        ----------
        key : str
            O campo.
        required : bool, optional
            Se a falta do campo é um problema.
        nullable : bool, optional
            Se `null` é válido.

        Returns
        -------
        Section or None
            A seção aninhada, None quando ausente, nula ou se não for um
            mapeamento.
        """
        value = self._read(key, "map", required, nullable)
        if value is None:
            return None
        return Section(f"{self.label}.{key}", value, self.problems)

    def items(self, key: str, *, required: bool = True) -> list[Any]:
        """Lê um campo de lista.

        Parameters
        ----------
        key : str
            O campo.
        required : bool, optional
            Se a falta do campo é um problema.

        Returns
        -------
        list of Any
            Os itens; vazio quando ausente ou se não for uma lista.
        """
        value = self._read(key, "list", required, False)
        return [] if value is None else cast("list[Any]", value)

    def texts(self, key: str, *, required: bool = True) -> list[str]:
        """Lê uma lista de textos.

        Parameters
        ----------
        key : str
            O campo.
        required : bool, optional
            Se a falta do campo é um problema.

        Returns
        -------
        list of str
            Os textos; vazio quando ausente ou malformada.
        """
        found = self.items(key, required=required)
        if all(isinstance(item, str) for item in found):
            return cast("list[str]", found)
        self.fail(key, "must be a list of strings")
        return []

    def one_or_more(self, key: str) -> tuple[str, ...]:
        """Lê um campo que é um texto ou uma lista não vazia deles.

        Parameters
        ----------
        key : str
            O campo.

        Returns
        -------
        tuple of str
            Os textos; vazio, depois de relatar, quando o campo não é
            nenhum dos dois (e quando falta).
        """
        raw = self.get(key)
        if isinstance(raw, str):
            return (raw,)
        if isinstance(raw, list) and raw:
            found = cast("list[Any]", raw)
            if all(isinstance(item, str) for item in found):
                return tuple(cast("list[str]", found))
        self.fail(key, "must be a string or a list of strings")
        return ()

    def names(self) -> list[str]:
        """Lista as chaves que o mapeamento tem.

        Returns
        -------
        list of str
            As chaves, na ordem do arquivo.
        """
        return list(self.raw)

    def get(self, key: str) -> Any:
        """Pega um valor cru, marcando a chave como conhecida.

        Parameters
        ----------
        key : str
            O campo.

        Returns
        -------
        Any
            O valor cru, None quando ausente.
        """
        self.seen.add(key)
        return self.raw.get(key)

    def done(self) -> None:
        """Relata as chaves que ninguém leu e que o esquema não define."""
        self.problems.extend(
            f"{self.label}.{key} is not a field of the schema"
            for key in self.raw
            if key not in self.seen
        )


def open_section(raw: Any, label: str) -> tuple[Section, list[str]]:
    """Abre a seção raiz de um arquivo e a lista de seus problemas.

    Parameters
    ----------
    raw : Any
        O YAML lido.
    label : str
        O nome usado nas mensagens.

    Returns
    -------
    tuple of (Section, list of str)
        A seção raiz e os problemas que ela vai preencher.
    """
    problems: list[str] = []
    return Section(label, raw, problems), problems


def finish(top: Section, problems: list[str]) -> None:
    """Confere se não há chave desconhecida e levanta o que foi achado.

    Parameters
    ----------
    top : Section
        A seção raiz do arquivo.
    problems : list of str
        O que as seções juntaram.

    Raises
    ------
    SchemaError
        Se uma chave for desconhecida ou `problems` não estiver vazio.
    """
    top.done()
    raise_if(problems)


def raise_if(problems: list[str]) -> None:
    """Levanta o erro de esquema dos problemas, quando há algum.

    Parameters
    ----------
    problems : list of str
        O que as seções juntaram.

    Raises
    ------
    SchemaError
        Se `problems` não estiver vazio.
    """
    if problems:
        raise SchemaError(problems)


def present(value: Any) -> Any:
    """Pega um valor que o `raise_if` já garantiu existir.

    Parameters
    ----------
    value : Any
        Um campo lido depois que os problemas foram conferidos.

    Returns
    -------
    Any
        O mesmo valor.

    Raises
    ------
    SchemaError
        Se o valor for None, o que só acontece quando um leitor esqueceu
        de relatar o campo como problema.
    """
    if value is None:
        raise SchemaError(["a required field was read as missing"])
    return value
