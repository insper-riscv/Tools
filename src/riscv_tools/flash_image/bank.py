"""A imagem de um banco, montada a partir da configuração do projeto.

Uma plataforma cuja memória de boot escolhe o banco pelo cabeçalho (o
`instr_banks.banks` do mapa dela) só roda um programa que começa pela
página de cabeçalho. A configuração diz para qual banco os programas são
ligados:

```yaml
flash_image: {bank: A, version: 1}
```

e `instr_banks.banks`, que vem do mapa da plataforma, lista os bancos
com `name`, `base` e `size`.
"""

from pathlib import Path
from typing import Any

from riscv_tools.flash_image.header import ImageError, pack


def image_for_config(
    cfg: dict[str, Any], build_dir: Path, name: str, bin_: Path
) -> tuple[Path, int | None]:
    """Empacota o binário de um programa na imagem do banco dele.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada do projeto, com `flash_image` e
        `instr_banks.banks`.
    build_dir : Path
        Onde a imagem empacotada é gravada.
    name : str
        O nome do programa, para o arquivo.
    bin_ : Path
        O binário plano que o ligador gravou, ligado a partir do fim da
        página de cabeçalho do banco.

    Returns
    -------
    tuple of (Path, int or None)
        O arquivo a converter e o endereço do primeiro byte dele na
        memória de instruções. Devolve o próprio binário e None quando a
        configuração não tem `flash_image`.

    Raises
    ------
    ImageError
        Se a configuração nomeia um banco que o mapa não tem, ou se o
        programa não cabe nele.
    """
    spec = cfg.get("flash_image")
    if not spec:
        return bin_, None
    flash: dict[str, Any] = cfg.get("instr_banks") or {}
    listed: list[dict[str, Any]] = flash.get("banks") or []
    banks: dict[str, dict[str, Any]] = {
        str(bank["name"]): bank for bank in listed
    }
    wanted = str(spec["bank"])
    if wanted not in banks:
        raise ImageError(
            f"flash_image.bank {wanted} is not in the platform map"
        )
    base = int(banks[wanted]["base"])
    size = int(banks[wanted]["size"])
    image = pack(bin_.read_bytes(), int(spec.get("version", 1)), size)
    packed = build_dir / f"{name}.image.bin"
    packed.write_bytes(image)
    return packed, base
