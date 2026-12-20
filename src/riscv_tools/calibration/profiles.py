"""A lista dos perfis a medir, lida de um arquivo de dados.

``boards/calibration/profiles/<family>.yaml`` nomeia os perfis da seção
7.6 do plano. Para cada um, diz o que mudar no ``platform.yaml`` do
projeto e que generics passar ao comando de compilação. O nome do perfil
é o da matriz do Core (``rv32im_zicntr_zifencei``), e a base e as
extensões são lidas dele.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

import yaml

from riscv_tools.fit_estimate import (
    CacheSpec,
    HpmSpec,
    IsaSpec,
    ProfileSpec,
)
from riscv_tools.memory_map.core_profile import LETTERS, NAME_ORDER

DEFAULT_HPM_COUNTERS = 29
DEFAULT_HPM_WIDTH = 64
KNOWN_EXTENSIONS = NAME_ORDER
BASES = ("rv32i", "rv32e", "rv64i", "rv64e")
GENERIC_HPM_COUNTERS = "HPM_COUNTERS"
GENERIC_HPM_WIDTH = "HPM_WIDTH"
# O id vira o nome de uma pasta de trabalho e do arquivo do registro.
_ID = re.compile(r"(?!.*\.\.)[A-Za-z0-9_][A-Za-z0-9_.-]*")


@dataclass(frozen=True)
class CacheSizes:
    """As caches de um perfil.

    Parameters
    ----------
    icache_kbit : int
        Cache de instruções em kbit.
    dcache_kbit : int
        Cache de dados em kbit.
    """

    icache_kbit: int = 32
    dcache_kbit: int = 32


@dataclass(frozen=True)
class Role:
    """Para que um perfil serve no ajuste.

    Parameters
    ----------
    holdout : bool
        Fica fora do ajuste, para validá-lo.
    outside : bool
        Medido, mas fora do domínio linear do modelo (por exemplo, uma
        cache que a síntese transforma em registradores), e por isso não
        entra no ajuste nem nos erros.
    """

    holdout: bool = False
    outside: bool = False


@dataclass(frozen=True)
class ProfileDef:
    """Um perfil a medir.

    As propriedades ``icache_kbit``, ``dcache_kbit``, ``holdout`` e
    ``outside`` leem os grupos ``caches`` e ``role``.

    Parameters
    ----------
    id : str
        Nome do registro (``p4_hpm_4x40``).
    group : int
        Linha da tabela da seção 7.6 do plano (1 a 9).
    profile : str
        Nome do perfil da matriz do Core.
    extras : tuple of str
        ``extras`` da plataforma nesta execução.
    caches : CacheSizes
        Caches de instruções e de dados em kbit.
    generics : dict of {str: int}
        Generics do topo passados ao comando de compilação.
    role : Role
        Se o perfil fica fora do ajuste ou fora do modelo.
    """

    id: str
    group: int
    profile: str
    extras: tuple[str, ...] = ()
    caches: CacheSizes = CacheSizes()
    generics: dict[str, int] = field(default_factory=dict[str, int])
    role: Role = Role()

    @property
    def icache_kbit(self) -> int:
        """Dá a cache de instruções em kbit."""
        return self.caches.icache_kbit

    @property
    def dcache_kbit(self) -> int:
        """Dá a cache de dados em kbit."""
        return self.caches.dcache_kbit

    @property
    def holdout(self) -> bool:
        """Diz se o perfil fica fora do ajuste."""
        return self.role.holdout

    @property
    def outside(self) -> bool:
        """Diz se o perfil está fora do domínio linear."""
        return self.role.outside


@dataclass(frozen=True)
class ProjectFiles:
    """Do que é feito o projeto medido.

    Parameters
    ----------
    platform : str
        YAML de plataforma do projeto, relativo à raiz dele.
    synth : str
        Script de compilação do projeto, relativo à raiz dele. Vazio
        quando o projeto é escrito pelo ``board generate`` (``board`` é
        definido).
    qsf : str
        Arquivo de configuração do Quartus, relativo à raiz dele. Vazio
        com ``board``.
    board : str
        Placa de ``boards/``. Quando definida, o harness escreve o
        projeto com ``board generate`` e o compila com o único script de
        compilação do ``program`` no lugar do script escrito à mão.
    targets : tuple of str
        Componentes cujo fecho de fontes o ``board generate`` lista no
        projeto (``--target``), mais o pacote do mapa de memória.
    """

    platform: str
    synth: str = ""
    qsf: str = ""
    board: str = ""
    targets: tuple[str, ...] = ()


@dataclass(frozen=True)
class ModelTerms:
    """Com o que o modelo da família é ajustado.

    Parameters
    ----------
    bits_per_block : int
        Bits de um bloco de RAM da família.
    reference_kbit : int
        Tamanho de cache que o termo base já contém.
    fixed : dict of {str: float}
        Termos presos num valor (os que o topo fixo absorve).
    known_fit : dict of {str: Any}
        ``profile`` e ``alms`` (uma faixa) conhecidos após o fit.
    """

    bits_per_block: int
    reference_kbit: int
    fixed: dict[str, float]
    known_fit: dict[str, Any]


@dataclass(frozen=True)
class ProfileList:
    """O plano de medição de uma família.

    As propriedades ``platform``, ``synth``, ``qsf``, ``board``,
    ``targets``, ``bits_per_block``, ``reference_kbit``, ``fixed`` e
    ``known_fit`` leem os grupos ``project`` e ``model``.

    Parameters
    ----------
    family : str
        Identificador da família.
    unit : str
        ``"alm"`` ou ``"le"``.
    seed : int
        Semente do posicionamento passada ao script.
    project : ProjectFiles
        A plataforma, os scripts e a placa do projeto.
    model : ModelTerms
        Os termos do modelo, com o tamanho do bloco, a cache de
        referência, os termos fixos e o fit já conhecido.
    profiles : tuple of ProfileDef
        Os perfis.
    """

    family: str
    unit: str
    seed: int
    project: ProjectFiles
    model: ModelTerms
    profiles: tuple[ProfileDef, ...]

    @property
    def platform(self) -> str:
        """Dá o YAML de plataforma do projeto."""
        return self.project.platform

    @property
    def synth(self) -> str:
        """Dá o script de compilação do projeto."""
        return self.project.synth

    @property
    def qsf(self) -> str:
        """Dá o arquivo de configuração do Quartus."""
        return self.project.qsf

    @property
    def board(self) -> str:
        """Dá a placa para a qual o projeto é gerado."""
        return self.project.board

    @property
    def targets(self) -> tuple[str, ...]:
        """Dá os componentes que o ``board generate`` lista."""
        return self.project.targets

    @property
    def bits_per_block(self) -> int:
        """Dá os bits de um bloco de RAM da família."""
        return self.model.bits_per_block

    @property
    def reference_kbit(self) -> int:
        """Dá o tamanho de cache que o termo base já contém."""
        return self.model.reference_kbit

    @property
    def fixed(self) -> dict[str, float]:
        """Dá os termos presos num valor."""
        return self.model.fixed

    @property
    def known_fit(self) -> dict[str, Any]:
        """Dá o fit conhecido após o fit."""
        return self.model.known_fit


def parse_profile_name(name: str) -> tuple[str, frozenset[str]]:
    """Separa o nome de um perfil em base e extensões.

    Parameters
    ----------
    name : str
        ``rv32i``, ``rv32im``, ``rv32im_zicntr_zifencei``, ...

    Returns
    -------
    tuple
        Uma de ``BASES`` e o conjunto de extensões (``M`` e os nomes das
        extensões Z).

    Raises
    ------
    ValueError
        Numa base ou extensão desconhecida.
    """
    head, *rest = name.split("_")
    base = head[:5]
    if base not in BASES:
        msg = f"unknown base in profile '{name}'"
        raise ValueError(msg)
    letters = head[5:]
    by_letter = dict(LETTERS)
    if set(letters) - set(by_letter):
        msg = f"unknown letter '{letters}' in profile '{name}'"
        raise ValueError(msg)
    found = {by_letter[letter] for letter in letters}
    by_lower = {item.lower(): item for item in KNOWN_EXTENSIONS}
    for token in rest:
        if token not in by_lower:
            msg = f"unknown extension '{token}' in profile '{name}'"
            raise ValueError(msg)
        found.add(by_lower[token])
    return base, frozenset(found)


def spec_of(definition: ProfileDef) -> ProfileSpec:
    """Monta a visão que o estimador tem de um perfil.

    Parameters
    ----------
    definition : ProfileDef
        O perfil.

    Returns
    -------
    ProfileSpec
        Base, extensões, extras, tamanho do Zihpm e caches. Periféricos,
        backends e memórias ficam vazios, porque o topo fixo do projeto
        os carrega em toda medição.
    """
    base, extensions = parse_profile_name(definition.profile)
    return ProfileSpec(
        isa=IsaSpec(base, extensions, frozenset(definition.extras)),
        hpm=HpmSpec(
            definition.generics.get(
                GENERIC_HPM_COUNTERS, DEFAULT_HPM_COUNTERS
            ),
            definition.generics.get(GENERIC_HPM_WIDTH, DEFAULT_HPM_WIDTH),
        ),
        caches=CacheSpec(
            float(definition.icache_kbit), float(definition.dcache_kbit)
        ),
    )


def _profile_id(value: str) -> str:
    """Confere que um id é um nome simples e não um caminho."""
    if _ID.fullmatch(value) is None:
        msg = f"profile id {value!r}: only letters, digits, '_', '.' and '-'"
        raise ValueError(msg)
    return value


def _profile(entry: Mapping[str, Any]) -> ProfileDef:
    """Lê uma entrada da lista ``profiles``."""
    generics = cast("Mapping[str, int]", entry.get("generics") or {})
    return ProfileDef(
        id=_profile_id(str(entry["id"])),
        group=int(entry["group"]),
        profile=str(entry["profile"]),
        extras=tuple(str(item) for item in entry.get("extras") or ()),
        caches=CacheSizes(
            int(entry.get("icache_kbit", 32)),
            int(entry.get("dcache_kbit", 32)),
        ),
        generics={str(k): int(v) for k, v in generics.items()},
        role=Role(
            bool(entry.get("holdout", False)),
            bool(entry.get("outside", False)),
        ),
    )


def _floats(node: Any) -> dict[str, float]:
    """Lê um mapa de números, vazio quando a seção falta."""
    items = cast("Mapping[str, Any]", node or {})
    return {str(key): float(value) for key, value in items.items()}


def load_profile_list(path: Path) -> ProfileList:
    """Lê o plano de medição de uma família.

    Parameters
    ----------
    path : Path
        ``boards/calibration/profiles/<family>.yaml``.

    Returns
    -------
    ProfileList
        O plano.

    Raises
    ------
    ValueError
        Num campo ausente, num id repetido, num id que não é nome
        simples ou num nome de perfil que a matriz não faz.
    """
    data = cast(
        "Mapping[str, Any]", yaml.safe_load(path.read_text(encoding="utf-8"))
    )
    try:
        project = cast("Mapping[str, Any]", data["project"])
        profiles = tuple(_profile(entry) for entry in data["profiles"])
        plan = ProfileList(
            family=str(data["family"]),
            unit=str(data["unit"]),
            seed=int(project.get("seed", 5)),
            project=ProjectFiles(
                platform=str(project["platform"]),
                synth=str(project.get("synth", "")),
                qsf=str(project.get("qsf", "")),
                board=str(project.get("board", "")),
                targets=tuple(
                    str(item) for item in project.get("targets") or ()
                ),
            ),
            model=ModelTerms(
                bits_per_block=int(data["bits_per_block"]),
                reference_kbit=int(data.get("reference_kbit", 0)),
                fixed=_floats(data.get("fixed")),
                known_fit=dict(
                    cast("Mapping[str, Any]", data.get("known_fit") or {})
                ),
            ),
            profiles=profiles,
        )
        if not plan.board and not (plan.synth and plan.qsf):
            msg = "the project names neither a board nor synth and qsf"
            raise KeyError(msg)
    except (KeyError, TypeError) as error:
        msg = f"{path}: incomplete profile list ({error!r})"
        raise ValueError(msg) from error
    ids = [item.id for item in profiles]
    if len(set(ids)) != len(ids):
        msg = f"{path}: repeated profile id"
        raise ValueError(msg)
    for item in profiles:
        parse_profile_name(item.profile)
    return plan
