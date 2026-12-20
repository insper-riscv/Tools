"""O README escrito na pasta de um projeto novo."""

from pathlib import Path

README_FILE = "README.md"

_PT = """\
# {title}

Projeto criado por `riscv-tools new-project`.

| Campo | Valor |
| :--- | :--- |
| Identificador | `{slug}` |
| Placa | `{board}` |
| Plataforma | `{repo}/{platform}` |

Comandos, na pasta deste projeto: `./rt project doctor`,
`./rt project build`, `./rt project flash <arquivo>.mif` e
`./rt project help`.
"""

_EN = """\
# {title}

Project created by `riscv-tools new-project`.

| Field | Value |
| :--- | :--- |
| Identifier | `{slug}` |
| Board | `{board}` |
| Platform | `{repo}/{platform}` |

Commands, in the folder of this project: `./rt project doctor`,
`./rt project build`, `./rt project flash <file>.mif` and
`./rt project help`.
"""


def write_readme(
    project: Path,
    language: str,
    fields: dict[str, str],
) -> Path:
    """Escreve o README de um projeto, com o nome como foi digitado.

    O nome vai num título Markdown, por isso um caractere que o Markdown
    leria como marcação é escapado.

    Parameters
    ----------
    project : Path
        A pasta do projeto.
    language : str
        `pt` ou `en`.
    fields : dict of {str: str}
        `title`, `slug`, `board`, `repo` e `platform`.

    Returns
    -------
    Path
        O arquivo escrito.
    """
    safe = dict(fields)
    safe["title"] = fields["title"].replace("_", "\\_")
    path = project / README_FILE
    text = (_PT if language == "pt" else _EN).format(**safe)
    path.write_text(text, encoding="utf-8")
    return path
