"""Trata o que as memórias simuladas exigem do GHDL e do hospedeiro."""

import re
import resource
from pathlib import Path

# O maior armazenamento de FLASH que se simula: o GHDL gasta cerca de
# 3 KiB de memória do hospedeiro por byte, e este já pede 24 GiB.
MAX_FLASH_STORAGE_BYTES = 8 << 20
# A constante como o `generate-memory-map` a escreve no pacote do mapa.
_STORAGE = re.compile(
    r"^\s*constant\s+FLASH_STORAGE_BYTES\s*:\s*positive\s*:=\s*(\d+)\s*;",
    re.MULTILINE,
)


def raise_stack_limit() -> None:
    """Raise the soft stack limit of this process to the hard one.

    The simulated memories are signal arrays, and GHDL allocates them on
    the stack. With the usual 8 MiB a memory of 1 MiB already ends the
    simulation with exit code 255 and no message. The processes started
    afterwards inherit the limit.
    """
    _soft, hard = resource.getrlimit(resource.RLIMIT_STACK)
    resource.setrlimit(resource.RLIMIT_STACK, (hard, hard))


def check_flash_storage(sources: list[str]) -> None:
    """Refuse a map whose FLASH storage cannot be simulated.

    The storage of the simulated FLASH covers every address from zero to
    the end of the FLASH, so a high base makes it huge even for a small
    FLASH, and GHDL then runs out of memory or never ends.

    Parameters
    ----------
    sources : list of str
        The VHDL files of the simulation; the memory map package among
        them gives the storage.

    Raises
    ------
    SystemExit
        If the storage is larger than `MAX_FLASH_STORAGE_BYTES`.
    """
    for source in sources:
        path = Path(source)
        if not path.is_file():
            continue
        found = _STORAGE.search(path.read_text(encoding="utf-8"))
        if found and int(found[1]) > MAX_FLASH_STORAGE_BYTES:
            raise SystemExit(
                f"{path.name}: the simulation needs a FLASH storage of "
                f"{int(found[1]) >> 20} MiB (every address from 0 to the "
                "end of the FLASH) and the limit is "
                f"{MAX_FLASH_STORAGE_BYTES >> 20} MiB; put the instruction "
                "memory at a lower address or run the program in Spike"
            )
