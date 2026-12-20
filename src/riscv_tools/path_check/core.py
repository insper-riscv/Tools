r"""Verifica se existem os caminhos que a config de um projeto cita.

Um manifesto (YAML) lista as referências a verificar:

```yaml
references:
  - name: sim sources
    file: Tests/tools/riscv_build/config.yaml
    yaml: sim.vhdl_sources    # caminho com pontos; `*` percorre o nó
    base: Tests               # a que os caminhos são relativos
  - name: quartus project
    file: tests/FPGA/core/quartus/core_fpga_test.qsf
    pattern: 'VHDL_FILE (\S+)'  # grupo 1 de cada ocorrência
  - name: directories
    paths: [src, tests/FPGA]  # caminhos literais
```

`file` e `base` são relativos à raiz; `base` pode ser `@file` (o
diretório do arquivo que referencia, o padrão). Um valor com variável de
ambiente (`$QUARTUS_ROOTDIR/...`) é ignorado. Uma referência que não
produz nenhum caminho falha, a menos que tenha `optional` verdadeiro.
"""

import os
import re
from pathlib import Path
from typing import Any, cast

import yaml


def _children(node: Any) -> list[Any]:
    """Lista os valores que o curinga `*` percorre.

    Parameters
    ----------
    node : Any
        Um nó de YAML já interpretado.

    Returns
    -------
    list of Any
        Os valores de um mapeamento, a própria lista, ou nada no caso de
        um escalar.
    """
    if isinstance(node, dict):
        return list(cast(dict[str, Any], node).values())
    if isinstance(node, list):
        return cast("list[Any]", node)
    return []


def _walk(node: Any, keys: list[str]) -> list[Any]:
    """Segue um caminho pontilhado no YAML, com `*` como curinga.

    Parameters
    ----------
    node : Any
        O documento interpretado ou uma parte dele.
    keys : list of str
        Os componentes restantes do caminho.

    Returns
    -------
    list of Any
        Todos os valores que o caminho alcança; vazia quando ele não
        existe.
    """
    if not keys:
        return [node]
    key, rest = keys[0], keys[1:]
    if key == "*":
        return [leaf for c in _children(node) for leaf in _walk(c, rest)]
    if isinstance(node, dict) and key in node:
        return _walk(cast(dict[str, Any], node)[key], rest)
    return []


def _strings(values: list[Any]) -> list[str]:
    """Achata valores que são strings ou listas de strings.

    Parameters
    ----------
    values : list of Any
        Valores alcançados em um documento.

    Returns
    -------
    list of str
        As strings entre eles, com as listas expandidas; o resto é
        descartado.
    """
    out: list[str] = []
    for value in values:
        if isinstance(value, str):
            out.append(value)
        elif isinstance(value, list):
            out += [v for v in cast("list[Any]", value) if isinstance(v, str)]
    return out


def _base_of(reference: dict[str, Any], file: Path, root: Path) -> Path:
    """Retorna o diretório base dos caminhos relativos da referência.

    Parameters
    ----------
    reference : dict of {str: Any}
        Uma entrada do manifesto, opcionalmente com `base`.
    file : Path
        O arquivo que referencia.
    root : Path
        A raiz a que `base` é relativo.

    Returns
    -------
    Path
        O diretório do arquivo para `@file` (o padrão); caso contrário,
        a base sob a raiz.
    """
    base = reference.get("base", "@file")
    return file.parent if base == "@file" else root / base


def _found_in(reference: dict[str, Any], file: Path) -> list[str]:
    """Lê os textos de caminho de uma entrada `yaml` ou `pattern`.

    Parameters
    ----------
    reference : dict of {str: Any}
        Uma entrada do manifesto com `yaml` ou `pattern`.
    file : Path
        O arquivo a ler.

    Returns
    -------
    list of str
        Os textos de caminho encontrados.

    Raises
    ------
    ValueError
        Se a entrada não tem `yaml` nem `pattern`.
    """
    if "yaml" in reference:
        data = yaml.safe_load(file.read_text())
        return _strings(_walk(data, str(reference["yaml"]).split(".")))
    if "pattern" in reference:
        pattern: re.Pattern[str] = re.compile(
            str(reference["pattern"]), re.MULTILINE
        )
        if not pattern.groups:
            raise ValueError("`pattern` needs a capture group for the path")
        return [str(m.group(1)) for m in pattern.finditer(file.read_text())]
    raise ValueError("reference needs `paths`, `yaml` or `pattern`")


def collect(reference: dict[str, Any], root: Path) -> list[Path]:
    """Resolve os caminhos que uma referência cita.

    Parameters
    ----------
    reference : dict of {str: Any}
        Uma entrada do manifesto: `paths`, ou `file` com `yaml` ou
        `pattern`, e opcionalmente `base`.
    root : Path
        A raiz a que `file`, `base` e `paths` são relativos.

    Returns
    -------
    list of Path
        O caminho absoluto de cada referência; vazia quando a referência
        não produz nenhum. Valores com `$VARIABLE` ficam de fora.

    Raises
    ------
    ValueError
        Se a entrada não tem `paths` nem `file`, não tem `yaml` nem
        `pattern`, ou tem um `pattern` sem grupo.
    OSError
        Se `file` não puder ser lido.
    """
    if "paths" in reference:
        return [root / p for p in reference["paths"]]
    if "file" not in reference:
        raise ValueError("reference needs `paths` or `file`")
    file = root / reference["file"]
    base = _base_of(reference, file, root)
    found = _found_in(reference, file)
    return [base / p for p in found if "$" not in p]


def check_paths(manifest: Path, root: Path) -> tuple[int, list[str]]:
    """Verifica se existem todos os caminhos citados pelo manifesto.

    Parameters
    ----------
    manifest : Path
        O YAML do manifesto.
    root : Path
        A raiz a que os arquivos e as bases do manifesto são relativos.

    Returns
    -------
    tuple of (int, list of str)
        Quantos caminhos foram verificados, e uma mensagem por problema
        (um caminho ausente, um arquivo ilegível, uma referência sem
        `optional` que não produz nada).
    """
    data = cast(dict[str, Any], yaml.safe_load(manifest.read_text()) or {})
    references = cast(list[dict[str, Any]], data.get("references") or [])
    checked = 0
    problems: list[str] = []
    for reference in references:
        found, issues = _check_reference(reference, root)
        checked += found
        problems += issues
    return checked, problems


def _check_reference(
    reference: dict[str, Any], root: Path
) -> tuple[int, list[str]]:
    """Verifica os caminhos de uma referência do manifesto.

    Parameters
    ----------
    reference : dict of {str: Any}
        Uma entrada do manifesto.
    root : Path
        A raiz a que os arquivos e as bases da entrada são relativos.

    Returns
    -------
    tuple of (int, list of str)
        Quantos caminhos foram verificados, e uma mensagem por problema.
    """
    name = str(reference.get("name") or reference.get("file") or "paths")
    try:
        paths = collect(reference, root)
    except (ValueError, OSError, yaml.YAMLError, re.error) as exc:
        return 0, [f"{name}: {exc}"]
    problems: list[str] = []
    if not paths and not reference.get("optional"):
        problems.append(
            f"{name}: no path found (the list moved or was reformatted)"
        )
    for path in paths:
        if not path.exists():
            shown = Path(os.path.normpath(path)).relative_to(
                root, walk_up=True
            )
            problems.append(f"{name}: missing {shown}")
    return len(paths), problems
