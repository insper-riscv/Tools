"""The key that names a generated library."""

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
    """The libraries of a request cannot be found or generated."""


@dataclass(frozen=True)
class CacheKey:
    """What decides the content of a generated library.

    Parameters
    ----------
    march : str
        The `-march` value the library is built for.
    mabi : str
        The `-mabi` value.
    width : int
        32 or 64.
    picolibc_commit : str
        The commit of the picolibc the image carries.
    gcc_commit : str
        The commit of the GCC toolchain the image carries.
    threads : str, optional
        The threading model of `libstdc++`, `single` or `posix`.
    pthread : str, optional
        The digest of the `pthread` headers of the `posix` model.
    """

    march: str
    mabi: str
    width: int
    picolibc_commit: str
    gcc_commit: str
    threads: str = "single"
    pthread: str = ""

    def digest(self) -> str:
        """Hash the fields; without threads, the first five.

        Returns
        -------
        str
            The first 16 hexadecimal digits of the SHA-256.
        """
        fields = asdict(self)
        if self.threads == "single":
            # As chaves de antes das threads continuam as mesmas.
            del fields["threads"], fields["pthread"]
        text = json.dumps(fields, sort_keys=True)
        return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]

    def folder_name(self) -> str:
        """Name the folder of the key in the cache.

        Returns
        -------
        str
            The `-march`, the `-mabi`, the width, `posix` for the model
            with threads and the digest.
        """
        model = "" if self.threads == "single" else f"-{self.threads}"
        name = f"{self.march}-{self.mabi}-{self.width}{model}"
        return f"{name}-{self.digest()}"


def width_of(march: str) -> int:
    """Read the width a `-march` value asks for.

    Parameters
    ----------
    march : str
        A value that starts with `rv32` or `rv64`.

    Returns
    -------
    int
        32 or 64.

    Raises
    ------
    LibsBuildError
        The value starts with neither.
    """
    found = _WIDTH_RE.match(march.lower())
    if not found:
        raise LibsBuildError(f"not a 32 or 64 bit -march value: {march!r}")
    return int(found[1])


def library_march(march: str) -> str:
    """Drop from a `-march` value the extensions the libraries ignore.

    Parameters
    ----------
    march : str
        The `-march` value of a request.

    Returns
    -------
    str
        The same value without the extensions of `NEUTRAL_EXTENSIONS`
        and with `Zca` in place of `Zcmop`, so that two requests that
        differ only by them share one library.
    """
    first, *rest = march.split("_")
    kept: list[str] = []
    for token in rest:
        name = _VERSION_RE.sub("", token.lower())
        if name not in NEUTRAL_EXTENSIONS:
            kept.append(_REPLACED.get(name, token))
    return "_".join([first, *dict.fromkeys(kept)])
