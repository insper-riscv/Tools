"""Registros que as verificações dos guias compartilham."""

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

EXIT_OK = 0
EXIT_VIOLATIONS = 1
EXIT_USAGE = 2
EXIT_MISSING_TOOL = 3

LANGUAGES = (
    "python",
    "vhdl",
    "c-cpp",
    "rust",
    "bash",
    "dockerfile",
    "markdown",
    "dart",
)


class Finding(NamedTuple):
    """Um problema como um leitor o tira da saída de uma ferramenta.

    Attributes
    ----------
    path : str
        O arquivo, relativo ao repositório quando está dentro dele;
        vazio quando a ferramenta não nomeia nenhum.
    line : int
        A linha, 0 quando a ferramenta não diz.
    code : str
        O código da regra ou da mensagem, vazio quando a ferramenta não
        tem.
    message : str
        O que há de errado.
    """

    path: str
    line: int
    code: str
    message: str


@dataclass(frozen=True)
class Violation:
    """Um problema que uma ferramenta achou num repositório.

    Attributes
    ----------
    tool : str
        A ferramenta que o relatou.
    language : str
        A linguagem do guia a que ele pertence.
    path : str
        O arquivo, relativo ao repositório; vazio quando não há.
    line : int
        A linha, 0 quando não há.
    code : str
        O código da regra ou da mensagem.
    message : str
        O que há de errado.
    """

    tool: str
    language: str
    path: str
    line: int
    code: str
    message: str


Parser = Callable[[str], list[Finding]]


@dataclass(frozen=True)
class _ToolCommand:
    """O que é preciso para rodar uma ferramenta e ler o que ela diz.

    Attributes
    ----------
    name : str
        O nome mostrado no relatório.
    language : str
        A linguagem que a ferramenta confere.
    binary : str
        O executável que tem de existir; a primeira palavra do comando,
        a menos que a ferramenta rode por outro programa (`uv run`).
    command : list of str
        A linha de comando, rodada na raiz do repositório.
    parse : Parser
        Transforma a saída combinada em achados.
    """

    name: str
    language: str
    binary: str
    command: list[str]
    parse: Parser


@dataclass(frozen=True)
class ToolSpec(_ToolCommand):
    """Como rodar uma ferramenta e ler o que ela diz.

    Além dos campos de `_ToolCommand` (name, language, binary, command e
    parse), diz como corrigir, se precisa de rede e o que rodar no lugar
    do comando.

    Attributes
    ----------
    fix : list of str or None
        O comando que aplica as mudanças de um formatador; None para uma
        ferramenta que só lê.
    network : bool
        Verdadeiro quando a ferramenta precisa de rede; sem ela, falha.
    call : Callable or None
        Uma função rodada no lugar do comando, para uma verificação que
        mora neste pacote; devolve os achados.
    env : dict of str to str
        Variáveis somadas ao ambiente limpo do processo.
    lists : bool
        Verdadeiro para uma ferramenta cuja saída nomeia os problemas
        mesmo quando ela sai com 0, como o `shfmt -l` antigo.
    """

    fix: list[str] | None = None
    network: bool = False
    call: Callable[[], list[Finding]] | None = None
    env: dict[str, str] = field(default_factory=dict[str, str])
    lists: bool = False


@dataclass
class Context:
    """O que um adaptador precisa para montar os comandos da linguagem.

    Attributes
    ----------
    root : Path
        A raiz do repositório.
    guides : Path
        A pasta com `referencias/<language>/`.
    files : dict of str to list of str
        Os arquivos de cada linguagem, relativos à raiz.
    scratch : Path
        Uma pasta para as configurações que o adaptador gera.
    extra : dict of str to list of str
        Os argumentos que o `paths.yaml` acrescenta a cada ferramenta
        (`tree.guides`).
    """

    root: Path
    guides: Path
    files: dict[str, list[str]]
    scratch: Path
    extra: dict[str, list[str]] = field(default_factory=dict[str, list[str]])

    def arguments(self, tool: str) -> list[str]:
        """Dá os argumentos que o `paths.yaml` soma a uma ferramenta.

        Parameters
        ----------
        tool : str
            O nome da ferramenta no relatório.

        Returns
        -------
        list of str
            Os argumentos; vazia quando o repositório não acrescenta
            nenhum.
        """
        return self.extra.get(tool, [])

    def reference(self, language: str, name: str) -> Path:
        """Dá o arquivo de referência de uma linguagem.

        Parameters
        ----------
        language : str
            A pasta da linguagem dentro de `referencias/`.
        name : str
            O nome do arquivo.

        Returns
        -------
        Path
            O caminho do arquivo na pasta dos guias.
        """
        return self.guides / "referencias" / language / name
