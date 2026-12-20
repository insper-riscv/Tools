"""A chave que nomeia uma biblioteca gerada."""

import hashlib
import json
import re
from dataclasses import asdict, dataclass

# Extensões que não mudam o código de uma biblioteca C ou C++. Sem elas,
# uma biblioteca da imagem continua servindo ao núcleo.
NEUTRAL_EXTENSIONS = frozenset(
    {
        # Instruções de sistema: CSR, fence.i e leitura de contadores
        # só saem de assembly ou de intrínseco pedido pelo programa.
        "zicsr",
        "zifencei",
        "zicntr",
        "zihpm",
        # Dicas: pause, ntl.* e prefetch só saem de intrínseco, e sem
        # elas o programa tem o mesmo resultado.
        "zihintpause",
        "zihintntl",
        "zicbop",
        # Operações de cache e a espera em reserva, só por assembly.
        "zicbom",
        "zicboz",
        "zawrs",
        # May-be-operations: o GCC só as emite para a pilha sombra, que
        # pede Zicfiss.
        "zimop",
        # Propriedades da plataforma, sem instrução alguma: acessos
        # desalinhados, garantias da memória principal, tamanho de linha
        # e de reserva e o tempo constante do Zkt.
        "zicclsm",
        "ziccif",
        "ziccrse",
        "ziccamoa",
        "zic64b",
        "za64rs",
        "za128rs",
        "zkt",
    }
)
# O Zcmop traz o Zca, que muda o código; as operações em si, não.
_REPLACED = {"zcmop": "zca"}
_VERSION_RE = re.compile(r"\d+p\d+$")
_WIDTH_RE = re.compile(r"^rv(32|64)")


class LibsBuildError(RuntimeError):
    """As bibliotecas de um pedido não podem ser achadas nem geradas."""


@dataclass(frozen=True)
class CacheKey:
    """O que decide o conteúdo de uma biblioteca gerada.

    Parameters
    ----------
    march : str
        O valor de `-march` para o qual a biblioteca é construída.
    mabi : str
        O valor de `-mabi`.
    picolibc_commit : str
        O commit da picolibc que a imagem leva.
    gcc_commit : str
        O commit da toolchain GCC que a imagem leva.
    pthread : str, optional
        O resumo dos cabeçalhos de `pthread` do modelo de threads
        `posix` da `libstdc++`. Vazio sem threads.
    libgcc : bool, optional
        True quando a imagem só tem a `libgcc` padrão, de modo que a
        pasta precisa trazer a da variante.
    builder : str, optional
        O resumo dos scripts do gerador, para que um gerador alterado
        faça outra biblioteca. Vazio quando ele não dá nenhum.
    """

    march: str
    mabi: str
    picolibc_commit: str
    gcc_commit: str
    pthread: str = ""
    libgcc: bool = False
    builder: str = ""

    @property
    def width(self) -> int:
        """Lê a largura da chave a partir do `-march` dela.

        Returns
        -------
        int
            32 ou 64.
        """
        return width_of(self.march)

    @property
    def threads(self) -> str:
        """Nomeia o modelo de threads da `libstdc++`.

        Returns
        -------
        str
            `posix` com cabeçalhos de `pthread`, `single` sem eles.
        """
        return "posix" if self.pthread else "single"

    def digest(self) -> str:
        """Calcula o hash dos campos, sem os que estão no padrão.

        Returns
        -------
        str
            Os 16 primeiros dígitos hexadecimais do SHA-256.
        """
        fields = {**asdict(self), "width": self.width}
        # As chaves de antes das threads, da libgcc sob demanda e do
        # resumo do gerador continuam as mesmas.
        if self.pthread:
            fields["threads"] = self.threads
        else:
            del fields["pthread"]
        if not self.libgcc:
            del fields["libgcc"]
        if not self.builder:
            del fields["builder"]
        text = json.dumps(fields, sort_keys=True)
        return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]

    def folder_name(self) -> str:
        """Nomeia a pasta da chave no cache.

        Returns
        -------
        str
            O `-march`, o `-mabi`, a largura, `posix` para o modelo com
            threads e o resumo.
        """
        model = "" if self.threads == "single" else f"-{self.threads}"
        name = f"{self.march}-{self.mabi}-{self.width}{model}"
        return f"{name}-{self.digest()}"


def width_of(march: str) -> int:
    """Lê a largura que um valor de `-march` pede.

    Parameters
    ----------
    march : str
        Um valor que começa com `rv32` ou `rv64`.

    Returns
    -------
    int
        32 ou 64.

    Raises
    ------
    LibsBuildError
        O valor não começa com nenhum dos dois.
    """
    found = _WIDTH_RE.match(march.lower())
    if not found:
        raise LibsBuildError(f"not a 32 or 64 bit -march value: {march!r}")
    return int(found[1])


def library_march(march: str) -> str:
    """Tira de um `-march` as extensões que as bibliotecas ignoram.

    Parameters
    ----------
    march : str
        O valor de `-march` de um pedido.

    Returns
    -------
    str
        O mesmo valor sem as extensões de `NEUTRAL_EXTENSIONS` e com
        `Zca` no lugar de `Zcmop`, para que dois pedidos que só diferem
        por elas compartilhem uma biblioteca.
    """
    first, *rest = march.split("_")
    kept: dict[str, str] = {}
    for token in rest:
        name = _VERSION_RE.sub("", token.lower())
        if name not in NEUTRAL_EXTENSIONS:
            new = _REPLACED.get(name, token)
            kept.setdefault(_VERSION_RE.sub("", new.lower()), new)
    return "_".join([first, *kept.values()])
