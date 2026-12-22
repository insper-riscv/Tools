"""Confere o mapa de memória contra todas as cópias escritas à mão.

Um arquivo YAML é a fonte da verdade do mapa (bases e tamanhos das
regiões, as palavras reservadas no topo da memória de dados, os pontos
de entrada do boot, as janelas dos periféricos) e lista, em `checks`,
onde cada cópia fica e como ler o número dela.

Uma checagem nomeia um `file` (relativo à raiz do projeto), lê um valor
dele (uma expressão regular com um grupo de captura ou um caminho
`yaml` pontuado) e o compara com uma expressão `expect` sobre os
símbolos do mapa. Uma checagem cujo padrão não casa com nada falha.

Os símbolos são `<REGION>.base|size|end|words`,
`<reserved>.base|size|end`, `boot.entry`, `boot.wait_restart` e
`<PERIPHERAL>.base|size|window|index`.
As expressões aceitam `+ - * /` (só divisão exata), `log2()` (exato),
`clog2()` (arredondado para cima) e números hexadecimais, decimais, em
base do VHDL (`16#800#`) e com sufixo (`30K`, `0x800u`).
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import yaml

from riscv_tools.core_map.profile import profile_replaced, xlen_of
from riscv_tools.memory_map.expressions import evaluate
from riscv_tools.memory_map.platform_format import normalize
from riscv_tools.run_overrides import NO_OVERRIDES, Platform, RunOverrides

NUM_REGS = {"i": 32, "e": 16}
DEFAULT_ADDRESS_BITS = 32
MIN_ADDRESS_BITS = 1
MAX_ADDRESS_BITS = 64
MIN_WINDOW = 16


@dataclass(frozen=True)
class Mismatch:
    """Uma divergência (ou cópia ilegível) achada pela checagem.

    Parameters
    ----------
    check : str
        O nome da checagem, ou `platform` para um problema no próprio
        mapa.
    file : str
        O arquivo de onde o valor foi lido ("" para o próprio mapa).
    detail : str
        O que diverge, com os valores lido e esperado, ou por que não
        foi possível ler.
    """

    check: str
    file: str
    detail: str

    def __str__(self) -> str:
        """Formata a divergência em uma linha do relatório do comando.

        Returns
        -------
        str
            `check (file): detail`.
        """
        where = f" ({self.file})" if self.file else ""
        return f"{self.check}{where}: {self.detail}"


def load_platform(
    path: Path, overrides: RunOverrides = NO_OVERRIDES
) -> Platform:
    """Lê o arquivo YAML de uma plataforma.

    Parameters
    ----------
    path : Path
        O arquivo da plataforma.
    overrides : RunOverrides, optional
        As opções globais da linha de comando, que a plataforma passa a
        carregar.

    Returns
    -------
    Platform
        O mapa e as checagens já lidos, com as opções da execução
        (`--profile` e `--memory`) que valem para ele.

    Raises
    ------
    ValueError
        Se o arquivo não for um mapeamento.
    """
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: not a YAML mapping")
    platform = Platform(cast(dict[str, Any], data), overrides)
    normalize(platform, path, replaced=profile_replaced(platform))
    return platform


def _default_bits(platform: dict[str, Any]) -> int:
    """Dá a largura de uma plataforma sem `address_bits`, o XLEN."""
    try:
        return xlen_of(platform)
    except ValueError:
        # O nome de perfil inválido é relatado pelas conferências dele.
        return DEFAULT_ADDRESS_BITS


def address_bits(platform: dict[str, Any], xlen: int | None = None) -> int:
    """Lê a largura do endereço físico da plataforma.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada, com `address_bits`, um inteiro de 1 a
        64. O mapa define o limite inferior de fato.
    xlen : int, optional
        A largura que é o valor quando o campo falta, no lugar da do
        perfil da plataforma.

    Returns
    -------
    int
        A largura em bits.

    Raises
    ------
    ValueError
        Se o campo não for um inteiro de 1 a 64.
    """
    value = platform.get("address_bits", xlen or _default_bits(platform))
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or not MIN_ADDRESS_BITS <= value <= MAX_ADDRESS_BITS
    ):
        raise ValueError(
            f"address_bits must be an integer from {MIN_ADDRESS_BITS} to "
            f"{MAX_ADDRESS_BITS}, got {value!r}"
        )
    return value


def platform_list(platform: dict[str, Any], key: str) -> list[dict[str, Any]]:
    """Lê uma seção da plataforma que é uma lista de mapeamentos.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.
    key : str
        A seção (`regions`, `peripherals`, `checks`).

    Returns
    -------
    list of dict of {str: Any}
        A seção; vazia quando ausente.
    """
    return cast(list[dict[str, Any]], platform.get(key) or [])


def platform_dict(platform: dict[str, Any], key: str) -> dict[str, Any]:
    """Lê uma seção da plataforma que é um mapeamento.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.
    key : str
        A seção (`reserved`, `boot`).

    Returns
    -------
    dict of {str: Any}
        A seção; vazia quando ausente.
    """
    return cast(dict[str, Any], platform.get(key) or {})


def strict_periph(platform: dict[str, Any]) -> bool:
    """Lê a chave `strict_periph` da plataforma.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    bool
        O valor da chave; verdadeiro quando ela falta.

    Raises
    ------
    ValueError
        Se a chave existir e não for um booleano.
    """
    value = platform.get("strict_periph", True)
    if not isinstance(value, bool):
        raise ValueError(f"strict_periph must be true or false, not {value!r}")
    return value


def window_of(size: int) -> int:
    """Nomeia a janela de um periférico, derivada do tamanho dele.

    Parameters
    ----------
    size : int
        Os bytes de registradores do periférico.

    Returns
    -------
    int
        A menor potência de dois que não fica abaixo de `size`, nunca
        abaixo de `MIN_WINDOW` (16 bytes).
    """
    return 1 << (max(size, MIN_WINDOW) - 1).bit_length()


def _complete(raw: dict[str, Any], index: int) -> dict[str, Any]:
    """Completa um periférico com os números dele e a `window`.

    Parameters
    ----------
    raw : dict of {str: Any}
        A entrada como escrita.
    index : int
        A posição da entrada em `peripherals`.

    Returns
    -------
    dict of {str: Any}
        Uma cópia com `index` e, para cada um de `base` e `size` que a
        entrada dá, o número avaliado; `window` quando `size` é
        positivo. Um campo que falta continua faltando, para a validação
        relatar.
    """
    item = dict(raw)
    item["index"] = index
    for key in ("base", "size"):
        if key in raw:
            item[key] = evaluate(raw[key])
    if int(item.get("size", 0)) > 0:
        item["window"] = window_of(int(item["size"]))
    return item


def peripheral_list(platform: dict[str, Any]) -> list[dict[str, Any]]:
    """Lê os periféricos, cada um com `base`, `size` e `window`.

    Um periférico dá a `base` (absoluta, alinhada à janela dele) e o
    `size` (bytes de registradores). A janela é derivada, a menor
    potência de dois que não fica abaixo de `size`, com pelo menos 16
    bytes. O `index` de um periférico é a posição dele na lista, que é
    também a posição nas tabelas do SoC.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    list of dict of {str: Any}
        Uma cópia completada de cada entrada de `peripherals`.
    """
    return [
        _complete(raw, index)
        for index, raw in enumerate(platform_list(platform, "peripherals"))
    ]


def symbols(platform: dict[str, Any]) -> dict[str, int]:
    """Achata o mapa nos símbolos que as checagens podem nomear.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    dict of {str: int}
        `REGION.base|size|end|words`, `reserved.base|size|end`,
        `boot.entry|wait_restart`, `PERIPHERAL.base|size|window|index`.
    """
    out: dict[str, int] = {}
    for region in platform_list(platform, "regions"):
        base = evaluate(region["base"])
        size = evaluate(region["size"])
        name = region["name"]
        out |= {
            f"{name}.base": base,
            f"{name}.size": size,
            f"{name}.end": base + size,
            f"{name}.words": size // 4,
        }
    for name, item in platform_dict(platform, "reserved").items():
        base = evaluate(item["base"])
        size = evaluate(item["size"])
        out |= {
            f"{name}.base": base,
            f"{name}.size": size,
            f"{name}.end": base + size,
        }
    for key, value in (platform_dict(platform, "boot")).items():
        out[f"boot.{key}"] = evaluate(value)
    for periph in peripheral_list(platform):
        name = periph["name"]
        out[f"{name}.index"] = int(periph["index"])
        for key in ("base", "size", "window"):
            if key in periph:
                out[f"{name}.{key}"] = int(periph[key])
    return out
