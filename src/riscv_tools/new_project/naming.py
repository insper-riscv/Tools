"""O nome de um projeto e o identificador derivado dele."""

import re
import unicodedata

SLUG_PATTERN = "[a-z][a-z0-9]*(?:-[a-z0-9]+)*"
_SLUG = re.compile(SLUG_PATTERN)
_DIGITS = "0123456789"
_SEPARATORS = re.compile(r"[\s_-]+")


def _forbidden(title: str) -> str | None:
    """Encontra o primeiro caractere que um nome de projeto não aceita.

    Parameters
    ----------
    title : str
        O nome como foi digitado.

    Returns
    -------
    str or None
        O caractere, ou None quando todos são aceitos.
    """
    for char in title:
        letter = char.isalpha()
        if not (letter or char in _DIGITS or char in " -_"):
            return char
    return None


def check_title(title: str) -> str:
    """Valida o nome de um projeto como a pessoa digitou.

    O nome é um dado e nunca entra num comando de shell, num caminho ou
    num documento YAML sem antes virar um identificador ou ser escapado.

    Parameters
    ----------
    title : str
        O nome, com letras (maiúsculas ou minúsculas, com acentos),
        dígitos, espaços, hifens e sublinhados.

    Returns
    -------
    str
        O nome sem os espaços das pontas.

    Raises
    ------
    ValueError
        Se o nome estiver vazio, tiver só espaços ou tiver outro
        caractere (barra, ponto, aspas, caractere de controle).
    """
    clean = title.strip(" ")
    if not clean:
        raise ValueError("the project name is empty")
    bad = _forbidden(clean)
    if bad is not None:
        raise ValueError(
            f"the project name {title!r} has the character {bad!r}; use "
            "letters, digits, spaces, hyphens and underscores"
        )
    return clean


def slugify(title: str) -> str:
    """Deriva o identificador de um projeto a partir do nome.

    O identificador fica em minúsculas e sem acentos, com espaços e
    sublinhados trocados por hifens, hifens repetidos reunidos num só e
    nenhum nas pontas. Ele nomeia a pasta do projeto, a plataforma, os
    arquivos, as configurações e o projeto do Quartus.

    Parameters
    ----------
    title : str
        O nome como foi digitado.

    Returns
    -------
    str
        O identificador, que começa com letra e só tem letras
        minúsculas, dígitos e hifens isolados.

    Raises
    ------
    ValueError
        Se o nome não for aceito, ou se o identificador não começar com
        letra ou mantiver um caractere fora de `a-z` e `0-9`.
    """
    clean = check_title(title)
    plain = unicodedata.normalize("NFKD", clean)
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    slug = _SEPARATORS.sub("-", plain.lower()).strip("-")
    if _SLUG.fullmatch(slug) is None:
        raise ValueError(
            f"the project name {title!r} gives the identifier {slug!r}, "
            "which must start with a letter and use only a to z, digits "
            "and single hyphens"
        )
    return slug


def check_slug(slug: str) -> str:
    """Valida um identificador que vai nomear uma pasta ou um arquivo.

    Parameters
    ----------
    slug : str
        O identificador.

    Returns
    -------
    str
        O mesmo identificador.

    Raises
    ------
    ValueError
        Se ele não for formado por letras minúsculas, dígitos e hifens
        isolados, começando com letra.
    """
    if _SLUG.fullmatch(slug) is None:
        raise ValueError(
            f"identifier {slug!r} must use lower case letters, digits "
            "and hyphens"
        )
    return slug


def snake(name: str) -> str:
    """Transforma o nome de uma plataforma na forma usada em VHDL.

    Parameters
    ----------
    name : str
        Nome com hifens.

    Returns
    -------
    str
        O mesmo nome com sublinhados.
    """
    return name.replace("-", "_")
