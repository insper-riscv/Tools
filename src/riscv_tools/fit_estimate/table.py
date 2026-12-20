"""A tabela de calibração de uma família: um dado, trocável por arquivo.

``boards/calibration/<family>.yaml`` guarda a unidade, os coeficientes
e o erro esperado de uma família (seção 7.2 do plano). Um coeficiente
``null`` é uma medição ainda não feita. O vocabulário de extensões,
extras e periféricos é o dos catálogos do repositório, passado por quem
chama. Uma chave fora dele é recusada, para que o vocabulário fique em
um só lugar.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

import yaml

from riscv_tools.fit_estimate.policy import MAX_LOGIC_ERROR_PCT
from riscv_tools.memory_map.kinds import EXTERNAL

GROUPS = (
    "core",
    "extensions",
    "extras",
    "zihpm",
    "cache",
    "peripherals",
    "backends",
)
ZIHPM_KEYS = ("a0", "a1", "a2")
CACHE_KEYS = ("icache", "dcache")
CACHE_TERMS = ("c0", "c1")
CORE_KEYS = ("rv32i", "rv32e")
SCALARS = ("per_block_glue",)
UNITS = ("alm", "le")


@dataclass(frozen=True)
class Vocabulary:
    """Os nomes que uma tabela pode usar, dos catálogos do repositório.

    Parameters
    ----------
    extensions : frozenset of str
        ``extensions`` do ``matrix.yaml`` do Core.
    extras : frozenset of str
        ``extras`` do ``platform.yaml``.
    peripherals : frozenset of str
        ``peripherals`` do ``platform.yaml``.
    backends : frozenset of str
        Controladores de dispositivo (``sdram_16``, ``nor``, ...).
    """

    extensions: frozenset[str]
    extras: frozenset[str]
    peripherals: frozenset[str]
    backends: frozenset[str]


# Um termo por entidade do `Peripherals` que um `kind` externo usa.
EXTERNAL_TERMS = tuple(
    sorted(
        {
            variant.entity.upper()
            for kind in EXTERNAL.values()
            for variant in kind.variants.values()
        }
    )
)


DEFAULT_VOCABULARY = Vocabulary(
    extensions=frozenset(
        {
            "Zicclsm",
            "Zicsr",
            "Zicntr",
            "Zifencei",
            "Zimop",
            "Zicond",
            "Zmmul",
            "M",
        }
    ),
    extras=frozenset({"Zihintntl", "Zihintpause", "Interrupts", "Sscofpmf"}),
    peripherals=frozenset(
        {
            "CLINT",
            "PLIC_base",
            "PLIC_per_source",
            "UART",
            "DISPLAY",
            "FLASH_CTRL",
            *EXTERNAL_TERMS,
        }
    ),
    backends=frozenset({"sdram_16", "sdram_32", "nor", "sram"}),
)


@dataclass(frozen=True)
class CalibrationTable:
    """A calibração de uma família.

    Parameters
    ----------
    family : str
        Identificador da família.
    unit : str
        ``"alm"`` ou ``"le"``.
    coefficients : dict of {str: float or None}
        Mapa plano de um caminho (``core.rv32i``, ``zihpm.a1``,
        ``cache.icache.c1``, ``per_block_glue``) para o coeficiente.
    error : dict of {str: Any}
        ``rms_pct``, ``max_pct``, ``holdout`` e ``map_to_fit_ratio``.
    fmax : dict of {str: Any}
        Frequência medida por grau de velocidade.
    meta : dict of {str: Any}
        Ferramenta, perfis do ajuste e notas, mantidos como estão.
    """

    family: str
    unit: str
    coefficients: dict[str, float | None]
    error: dict[str, Any] = field(default_factory=dict[str, Any])
    fmax: dict[str, Any] = field(default_factory=dict[str, Any])
    meta: dict[str, Any] = field(default_factory=dict[str, Any])

    @property
    def logic_error_enabled(self) -> bool:
        """Diz se a família pode falhar por lógica estimada (V12)."""
        worst = self.error.get("max_pct")
        return worst is not None and float(worst) <= MAX_LOGIC_ERROR_PCT

    @property
    def map_to_fit_ratio(self) -> float | None:
        """Razão entre o fit e a síntese, None quando não medida."""
        ratio = self.error.get("map_to_fit_ratio")
        return None if ratio is None else float(ratio)


def flatten(coefficients: Mapping[str, Any]) -> dict[str, float | None]:
    """Transforma a seção aninhada de coeficientes em caminhos.

    Parameters
    ----------
    coefficients : mapping
        A seção ``coefficients`` do arquivo.

    Returns
    -------
    dict of {str: float or None}
        Uma entrada por folha.
    """
    flat: dict[str, float | None] = {}
    _walk("", coefficients, flat)
    return flat


def _walk(prefix: str, node: Any, flat: dict[str, float | None]) -> None:
    """Põe em ``flat`` as folhas abaixo de ``node``, pelo caminho."""
    if not isinstance(node, Mapping):
        flat[prefix] = None if node is None else float(node)
        return
    for key, value in cast("Mapping[str, Any]", node).items():
        _walk(f"{prefix}.{key}" if prefix else str(key), value, flat)


def nest(flat: Mapping[str, float | None]) -> dict[str, Any]:
    """Refaz a seção aninhada a partir das chaves de caminho.

    É o inverso de flatten.

    Parameters
    ----------
    flat : mapping
        Chaves de caminho com os coeficientes.

    Returns
    -------
    dict of {str: Any}
        A seção ``coefficients`` aninhada.
    """
    nested: dict[str, Any] = {}
    for path, value in flat.items():
        node = nested
        *parents, leaf = path.split(".")
        for key in parents:
            node = node.setdefault(key, {})
        node[leaf] = value
    return nested


def allowed_paths(vocabulary: Vocabulary | None) -> set[str] | None:
    """Devolve todos os caminhos de coeficiente válidos.

    Parameters
    ----------
    vocabulary : Vocabulary or None
        Nomes dos catálogos, None quando não são conhecidos.

    Returns
    -------
    set of str or None
        Os caminhos do esquema, None sem vocabulário.
    """
    if vocabulary is None:
        return None
    paths = {f"core.{key}" for key in CORE_KEYS}
    paths |= {f"extensions.{key}" for key in vocabulary.extensions}
    paths |= {f"extras.{key}" for key in vocabulary.extras}
    paths |= {f"zihpm.{key}" for key in ZIHPM_KEYS}
    paths |= {
        f"cache.{cache}.{term}" for cache in CACHE_KEYS for term in CACHE_TERMS
    }
    paths |= {f"peripherals.{key}" for key in vocabulary.peripherals}
    paths |= {f"backends.{key}" for key in vocabulary.backends}
    paths |= set(SCALARS)
    return paths


def _checked_coefficients(
    data: Mapping[str, Any], vocabulary: Vocabulary | None
) -> dict[str, float | None]:
    """Aplana os coeficientes de uma tabela e recusa os inválidos."""
    raw = cast("Mapping[str, Any]", data.get("coefficients") or {})
    for group in raw:
        if group not in (*GROUPS, *SCALARS):
            msg = f"unknown coefficient group '{group}'"
            raise ValueError(msg)
    try:
        flat = flatten(raw)
    except (TypeError, ValueError) as error:
        msg = f"coefficient is not a number: {error}"
        raise ValueError(msg) from error
    allowed = allowed_paths(vocabulary)
    for path in flat:
        if allowed is not None and path not in allowed:
            msg = f"coefficient '{path}' is not in the catalogs"
            raise ValueError(msg)
    return flat


def table_from_mapping(
    data: Mapping[str, Any], vocabulary: Vocabulary | None = None
) -> CalibrationTable:
    """Valida uma tabela já lida do YAML.

    Parameters
    ----------
    data : mapping
        Conteúdo de ``boards/calibration/<family>.yaml``.
    vocabulary : Vocabulary, optional
        Nomes dos catálogos. Com ele, uma chave fora dos catálogos é
        recusada.

    Returns
    -------
    CalibrationTable
        A tabela.

    Raises
    ------
    ValueError
        Quando falta um campo, a unidade não é ``alm`` nem ``le``, há um
        grupo fora do esquema, uma chave fora do vocabulário ou um
        coeficiente que não é número.
    """
    family = data.get("family")
    unit = data.get("unit")
    if not isinstance(family, str) or unit not in UNITS:
        msg = "table needs 'family' and a 'unit' of alm or le"
        raise ValueError(msg)
    flat = _checked_coefficients(data, vocabulary)
    known = {
        key: value
        for key, value in data.items()
        if key not in ("family", "unit", "coefficients", "error", "fmax")
    }
    return CalibrationTable(
        family=family,
        unit=str(unit),
        coefficients=flat,
        error=dict(cast("Mapping[str, Any]", data.get("error") or {})),
        fmax=dict(cast("Mapping[str, Any]", data.get("fmax") or {})),
        meta=known,
    )


def load_table(
    path: Path, vocabulary: Vocabulary | None = None
) -> CalibrationTable:
    """Lê uma tabela de calibração de um arquivo.

    Parameters
    ----------
    path : Path
        ``boards/calibration/<family>.yaml``.
    vocabulary : Vocabulary, optional
        Nomes dos catálogos, ver table_from_mapping.

    Returns
    -------
    CalibrationTable
        A tabela.

    Raises
    ------
    ValueError
        Como em table_from_mapping, ou quando o arquivo não é um mapa.
    """
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, Mapping):
        msg = f"{path}: not a mapping"
        raise ValueError(msg)
    return table_from_mapping(cast("Mapping[str, Any]", data), vocabulary)


def empty_table(
    family: str, unit: str, paths: Iterable[str] = ()
) -> CalibrationTable:
    """Cria uma tabela sem medições (todo coeficiente nulo).

    Parameters
    ----------
    family : str
        Identificador da família.
    unit : str
        ``"alm"`` ou ``"le"``.
    paths : iterable of str, optional
        Caminhos de coeficiente a listar como nulos.

    Returns
    -------
    CalibrationTable
        Uma tabela para a qual o estimador só emite V18.
    """
    return CalibrationTable(
        family=family,
        unit=unit,
        coefficients=dict.fromkeys(paths),
    )
