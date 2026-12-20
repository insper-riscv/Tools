"""Roda as verificações dos guias de contribuição num repositório."""

import json
import shutil
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from riscv_tools.guides import config
from riscv_tools.guides.adapters import ADAPTERS
from riscv_tools.guides.files import (
    GitListingError,
    extra_arguments,
    git_files,
    guide_files,
)
from riscv_tools.guides.model import (
    EXIT_MISSING_TOOL,
    EXIT_OK,
    EXIT_USAGE,
    EXIT_VIOLATIONS,
    LANGUAGES,
    Context,
    Finding,
    ToolSpec,
    Violation,
)
from riscv_tools.guides.parsers import raw_tail
from riscv_tools.process import NO_LIMIT, clean_environment, run_tool


@dataclass
class Report:
    """O que uma execução dos guias encontrou.

    Attributes
    ----------
    status : int
        O código de saída: 0, 1, 2 ou 3.
    violations : list of Violation
        Os problemas encontrados.
    problems : list of str
        Por que a execução não começou (status 2), ou as ferramentas que
        faltam na imagem (status 3).
    tools : dict of str to list of str
        As ferramentas de cada linguagem que o repositório tem.
    guides : str
        A pasta de onde veio a configuração.
    packaged : bool
        Verdadeiro quando essa pasta é a cópia que o pacote traz.
    """

    status: int = EXIT_OK
    violations: list[Violation] = field(default_factory=list[Violation])
    problems: list[str] = field(default_factory=list[str])
    tools: dict[str, list[str]] = field(default_factory=dict[str, list[str]])
    guides: str = ""
    packaged: bool = False

    def counts(self) -> dict[str, int]:
        """Conta as violações de cada ferramenta.

        Returns
        -------
        dict of str to int
            A contagem de cada `linguagem/ferramenta`, só das que têm
            alguma.
        """
        count = Counter(f"{v.language}/{v.tool}" for v in self.violations)
        return dict(sorted(count.items()))

    def as_json(self) -> str:
        """Escreve o relatório em JSON para o CI.

        Returns
        -------
        str
            Um objeto com as ferramentas, as violações, as contagens e o
            status.
        """
        return json.dumps(
            {
                "status": self.status,
                "guides": self.guides,
                "packaged": self.packaged,
                "problems": self.problems,
                "tools": self.tools,
                "summary": self.counts(),
                "violations": [vars(v) for v in self.violations],
            },
            indent=2,
        )

    def as_text(self) -> str:
        """Escreve o relatório para uma pessoa.

        Returns
        -------
        str
            Uma linha para cada violação e problema, e depois a contagem
            de cada ferramenta.
        """
        lines = [f"check-guides: {p}" for p in self.problems]
        lines.extend(
            f"{v.tool}: {v.path}:{v.line}: {v.code} {v.message}".replace(
                ": :0: ", ": "
            )
            for v in self.violations
        )
        lines.extend(f"{name}: {n}" for name, n in self.counts().items())
        return "\n".join(lines)


def _relative(path: str, root: Path) -> str:
    """Mostra o caminho de uma ferramenta relativo ao repositório.

    Parameters
    ----------
    path : str
        O caminho como a ferramenta o imprimiu.
    root : Path
        A raiz do repositório.

    Returns
    -------
    str
        O caminho relativo à raiz, ou o caminho sem mudança quando está
        fora dela.
    """
    try:
        return Path(path).resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path


def _execute(spec: ToolSpec, root: Path) -> list[Finding]:
    """Roda uma ferramenta e lê os achados dela.

    Parameters
    ----------
    spec : ToolSpec
        A ferramenta.
    root : Path
        A raiz do repositório.

    Returns
    -------
    list of Finding
        Os achados; vazia quando a ferramenta sai com 0, a menos que a
        saída dela seja a própria lista de problemas (`lists`).
    """
    if spec.call is not None:
        return spec.call()
    done = run_tool(
        spec.command,
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
        env={**clean_environment(), "NO_COLOR": "1", **spec.env},
        timeout=NO_LIMIT,
    )
    if not done.returncode:
        return spec.parse(done.stdout) if spec.lists else []
    output = done.stdout + done.stderr
    found = spec.parse(done.stdout) or spec.parse(output)
    if found:
        return found
    failure = raw_tail(output)
    if spec.network:
        failure = [
            f._replace(message=f"needs the network: {f.message}")
            for f in failure
        ]
    return failure


def _selected(
    root: Path, languages: list[str] | None
) -> tuple[dict[str, list[str]], list[str]]:
    """Escolhe as linguagens de uma execução.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    languages : list of str or None
        Os nomes pedidos; None para toda linguagem do repositório.

    Returns
    -------
    tuple of dict and list
        Os arquivos das linguagens escolhidas e os nomes desconhecidos.
    """
    present = guide_files(root)
    if languages is None:
        return present, []
    unknown = [name for name in languages if name not in LANGUAGES]
    return {n: present[n] for n in languages if n in present}, unknown


def _missing(specs: list[ToolSpec]) -> list[str]:
    """Acha as ferramentas que a imagem não tem.

    Parameters
    ----------
    specs : list of ToolSpec
        As ferramentas da execução.

    Returns
    -------
    list of str
        Uma linha para cada programa que falta, com a linguagem.
    """
    seen: dict[str, str] = {}
    for spec in specs:
        if spec.binary and shutil.which(spec.binary) is None:
            seen.setdefault(spec.binary, spec.language)
    return [f"{binary} (needed by {lang})" for binary, lang in seen.items()]


def _unused_arguments(root: Path) -> list[str]:
    """Recusa argumentos para uma verificação sem linha de comando.

    Parameters
    ----------
    root : Path
        A raiz do repositório.

    Returns
    -------
    list of str
        Um problema para cada nome desses em `tree.guides.arguments`,
        que de outro modo seria ignorado em silêncio.
    """
    named = extra_arguments(root)
    return [
        f"paths.yaml tree.guides.arguments: {tool} takes none"
        for tool in ("markdown-style", "bash-length", "bash-style")
        if tool in named
    ]


def _build(
    root: Path, files: dict[str, list[str]], scratch: Path, guides: Path
) -> dict[str, list[ToolSpec]]:
    """Pede a cada adaptador as ferramentas da sua linguagem.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    files : dict of str to list of str
        Os arquivos de cada linguagem.
    scratch : Path
        Uma pasta para configurações geradas.
    guides : Path
        A pasta com `referencias/`.

    Returns
    -------
    dict of str to list of ToolSpec
        As ferramentas de cada linguagem.
    """
    context = Context(root, guides, files, scratch, extra_arguments(root))
    return {name: ADAPTERS[name](context) for name in files}


def _normalized(
    spec: ToolSpec, found: list[Finding], root: Path
) -> list[Violation]:
    """Faz dos achados violações com caminhos dentro do repositório.

    Parameters
    ----------
    spec : ToolSpec
        A ferramenta que os relatou.
    found : list of Finding
        Os achados.
    root : Path
        A raiz do repositório.

    Returns
    -------
    list of Violation
        As violações.
    """
    return [
        Violation(
            spec.name,
            spec.language,
            _relative(f.path, root) if f.path else "",
            f.line,
            f.code,
            f.message,
        )
        for f in found
    ]


def check_guides(
    root: Path,
    languages: list[str] | None = None,
    fix: bool = False,
    only_list: bool = False,
) -> Report:
    """Confere um repositório contra os guias de contribuição.

    Parameters
    ----------
    root : Path
        A raiz do repositório, um repositório git.
    languages : list of str or None
        As linguagens a conferir; None para as que o repositório tem.
    fix : bool
        Aplica os formatadores antes de conferir.
    only_list : bool
        Preenche `tools` e `problems` sem rodar nenhuma ferramenta.

    Returns
    -------
    Report
        O resultado; status 2 para uso errado, 3 para ferramenta que
        falta, 1 para violações e 0 nos outros casos.
    """
    guides, packaged = config.guides_folder()
    report = Report(guides=str(guides), packaged=packaged)
    if not (root / ".git").exists():
        report.problems.append(f"{root} is not a git repository")
        report.status = EXIT_USAGE
        return report
    try:
        tracked = git_files(root)
    except GitListingError as err:
        report.problems.append(str(err))
        report.status = EXIT_USAGE
        return report
    if not tracked:
        report.problems.append(f"git tracks no file in {root}")
        report.status = EXIT_USAGE
        return report
    files, unknown = _selected(root, languages)
    if unknown:
        report.problems.append(f"unknown language: {', '.join(unknown)}")
    report.problems.extend(
        config.divergent_copies(root, tracked, guides, frozenset(files))
    )
    if "python" in files:
        report.problems.extend(config.divergent_tables(root))
    report.problems.extend(_unused_arguments(root))
    if report.problems:
        report.status = EXIT_USAGE
        return report
    with tempfile.TemporaryDirectory() as scratch:
        built = _build(root, files, Path(scratch), guides)
        specs = [s for group in built.values() for s in group]
        report.tools = {n: [s.name for s in g] for n, g in built.items()}
        if only_list:
            report.problems = [f"missing {m}" for m in _missing(specs)]
            return report
        return _run(report, specs, root, fix)


def _run(
    report: Report, specs: list[ToolSpec], root: Path, fix: bool
) -> Report:
    """Roda as ferramentas e preenche o relatório.

    Parameters
    ----------
    report : Report
        O relatório a preencher.
    specs : list of ToolSpec
        As ferramentas a rodar.
    root : Path
        A raiz do repositório.
    fix : bool
        Aplica os formatadores antes.

    Returns
    -------
    Report
        O mesmo relatório, com o status e as violações.
    """
    missing = _missing(specs)
    if missing:
        report.problems = [f"missing {m}" for m in missing]
        report.status = EXIT_MISSING_TOOL
        return report
    for spec in specs:
        if fix and spec.fix:
            run_tool(
                spec.fix,
                cwd=root,
                check=False,
                capture_output=True,
                timeout=NO_LIMIT,
            )
        report.violations.extend(_normalized(spec, _execute(spec, root), root))
    report.status = EXIT_VIOLATIONS if report.violations else EXIT_OK
    return report
