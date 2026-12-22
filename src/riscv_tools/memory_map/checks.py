"""Lê cada cópia escrita à mão do mapa de memória e a compara."""

import re
from pathlib import Path
from typing import Any, cast

import yaml

from riscv_tools.config_package.config_coherence import (
    coherence_problems,
    stale_problems,
)
from riscv_tools.core_map.profile import resolve
from riscv_tools.core_map.profile_need import needs_profile
from riscv_tools.memory_map.core import (
    Mismatch,
    load_platform,
    platform_dict,
    platform_list,
)
from riscv_tools.memory_map.expressions import evaluate
from riscv_tools.memory_map.problems import platform_problems
from riscv_tools.memory_map.symbol_table import symbol_table
from riscv_tools.memory_map.validation import hex_text
from riscv_tools.run_overrides import NO_OVERRIDES, RunOverrides


def _read_values(check: dict[str, Any], path: Path) -> list[str]:
    """Lê os textos crus de valor para os quais uma checagem aponta.

    Parameters
    ----------
    check : dict of {str: Any}
        A checagem, com `pattern` (um grupo de captura) ou `yaml`
        (caminho pontuado).
    path : Path
        O arquivo a ler.

    Returns
    -------
    list of str
        Uma entrada por casamento; vazio quando nada casou.

    Raises
    ------
    ValueError
        Se a checagem não tiver `pattern` nem `yaml`.
    """
    if "pattern" in check:
        pattern = re.compile(check["pattern"], re.MULTILINE)
        return [m.group(1) for m in pattern.finditer(path.read_text())]
    if "yaml" in check:
        node: Any = yaml.safe_load(path.read_text())
        for key in str(check["yaml"]).split("."):
            if not isinstance(node, dict) or key not in node:
                return []
            node = cast(dict[str, Any], node)[key]
        return [str(node)]
    raise ValueError("check needs `pattern` or `yaml`")


def _check_name(check: dict[str, Any]) -> str:
    """Nomeia uma checagem pelo `name`, ou pelo arquivo e valor."""
    return str(check.get("name") or f"{check['file']}: {check['expect']}")


def skipped_checks(
    platform_path: Path, root: Path, overrides: RunOverrides = NO_OVERRIDES
) -> list[Mismatch]:
    """Lista as checagens opcionais não rodadas por faltar o arquivo.

    Parameters
    ----------
    platform_path : Path
        O YAML da plataforma.
    root : Path
        A raiz do projeto a que os arquivos das checagens são relativos.
    overrides : RunOverrides, optional
        As opções globais da linha de comando (`--profile`, `--memory`).

    Returns
    -------
    list of Mismatch
        Uma entrada por checagem pulada, com o nome e o arquivo.
    """
    return [
        Mismatch(_check_name(c), c["file"], "optional file not found")
        for c in platform_list(
            load_platform(platform_path, overrides), "checks"
        )
        if c.get("optional") and not (root / c["file"]).is_file()
    ]


def _run_check(
    check: dict[str, Any],
    root: Path,
    table: dict[str, int],
    require_optional: bool,
) -> list[Mismatch]:
    """Roda uma checagem.

    Parameters
    ----------
    check : dict of {str: Any}
        A checagem, com `file`, `pattern` ou `yaml`, `expect` e,
        opcionalmente, `name` e `optional` (pula quando o arquivo
        falta).
    root : Path
        A raiz do projeto a que o arquivo é relativo.
    table : dict of {str: int}
        Os símbolos do mapa.
    require_optional : bool
        Relata como divergência o arquivo ausente de uma checagem
        opcional.

    Returns
    -------
    list of Mismatch
        Vazio quando todo casamento é igual ao valor esperado.
    """
    name = _check_name(check)
    path = root / check["file"]
    if not path.is_file():
        if check.get("optional") and not require_optional:
            return []
        return [Mismatch(name, check["file"], "file not found")]
    try:
        expected = evaluate(check["expect"], table)
        raw = _read_values(check, path)
    except (ValueError, OSError, re.error, yaml.YAMLError) as exc:
        return [Mismatch(name, check["file"], str(exc))]
    if not raw:
        return [
            Mismatch(name, check["file"], "nothing matched: the copy moved")
        ]
    problems: list[Mismatch] = []
    for text in raw:
        problem = _compare(check, name, text, expected)
        if problem is not None:
            problems.append(problem)
    return problems


def _compare(
    check: dict[str, Any], name: str, text: str, expected: int
) -> Mismatch | None:
    """Compara um valor lido de um arquivo com o esperado.

    Parameters
    ----------
    check : dict of {str: Any}
        A checagem, pelo `file` e `expect`.
    name : str
        O nome da checagem.
    text : str
        O texto cru do valor.
    expected : int
        O valor esperado.

    Returns
    -------
    Mismatch or None
        A divergência, ou None quando os valores são iguais.
    """
    try:
        actual = evaluate(text)
    except ValueError as exc:
        return Mismatch(name, check["file"], str(exc))
    if actual == expected:
        return None
    return Mismatch(
        name,
        check["file"],
        f"found {text.strip()} ({hex_text(actual)}), "
        f"expected {check['expect']} ({hex_text(expected)})",
    )


def _profile_problems(
    platform: dict[str, Any], platform_path: Path
) -> list[Mismatch]:
    """Roda as checagens da plataforma, com o perfil quando precisam.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.
    platform_path : Path
        O YAML da plataforma, que localiza a especificação de perfil.

    Returns
    -------
    list of Mismatch
        Os problemas da plataforma; a falha em resolver o perfil é um
        deles.
    """
    generics = None
    if needs_profile(platform, platform_dict(platform, "generate")):
        try:
            generics = resolve(platform, platform_path)[1]
        except ValueError as error:
            return [Mismatch("platform", "", str(error))]
    return platform_problems(platform, generics)


def check_memory_map(
    platform_path: Path,
    root: Path,
    *,
    require_optional: bool = False,
    overrides: RunOverrides = NO_OVERRIDES,
) -> tuple[int, list[Mismatch]]:
    """Valida o mapa de uma plataforma e confere cada cópia contra ele.

    Quando a plataforma escreve o pacote do mapa e o `config_pkg`
    (`generate.vhdl` e `generate.config_pkg`), os dois arquivos têm de
    concordar nas constantes que ambos levam.

    Parameters
    ----------
    platform_path : Path
        O YAML da plataforma.
    root : Path
        A raiz do projeto a que os arquivos das checagens são relativos.
    require_optional : bool, optional
        Faz falhar uma checagem opcional cujo arquivo falta, em vez de
        pulá-la, por padrão False.
    overrides : RunOverrides, optional
        As opções globais da linha de comando (`--profile`, `--memory`).

    Returns
    -------
    tuple of (int, list of Mismatch)
        Quantas checagens rodaram e as divergências (vazio quando tudo
        concorda).
    """
    platform = load_platform(platform_path, overrides)
    problems = _profile_problems(platform, platform_path)
    if problems:
        return 0, problems
    table = symbol_table(platform)
    checks = platform_list(platform, "checks")
    for check in checks:
        problems += _run_check(check, root, table, require_optional)
    # A comparação do arquivo inteiro só fala quando a dos dois pacotes
    # não achou o que dizer.
    problems += coherence_problems(platform, root) or stale_problems(
        platform, platform_path, root
    )
    return len(checks), problems
