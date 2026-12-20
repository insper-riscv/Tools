"""A ajuda curta que o comando imprime quando o projeto fica pronto."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from riscv_tools.memory_map import evaluate
from riscv_tools.memory_map.core import peripheral_list
from riscv_tools.new_project.layout import size_text

LANGUAGES = ("pt", "en")

_PT = """\
Projeto '{name}' pronto em {project}

Plataforma  {platform}
            (placa {board})
Perfil      {profile}
Memórias    {memories}
Periféricos
{peripherals}

Como mudar o projeto
  Edite {platform}
  e rode de novo, na pasta {repo}:
    riscv-tools generate-memory-map \\
      --platform {platform}
    riscv-tools check-memory-map \\
      --platform {platform}
  perfil       bloco `core` (`xlen`, `base`, `extensions`); o Tools
               infere o perfil da matriz, e os nomes válidos saem de
               riscv-tools profiles \\
                 --spec Core/profiles/matrix.yaml --format names
               (Interrupts e as outras extensões fora da matriz ficam
               na mesma lista `extensions`)
  memórias     `size` em `memory.instructions` e `memory.data`;
               mantenha `reserved` dentro dos dados e as bancas
               de `flash` dentro das instruções
  caches       `cache` (`size_bits`) do segmento de `memory`
  periféricos  um bloco de `peripherals` por periférico (a ordem é a dos
               índices), com `base`
               (endereço absoluto) e `size` (bytes de registradores);
               a janela é a menor potência de dois, de 16 bytes ou
               mais, e a base fica alinhada a ela. Um periférico
               externo novo precisa entrar também nos `requires` do
               componente da placa em paths.yaml

Próximos passos (na pasta do projeto, no computador com o Quartus)
  ./rt project doctor   confere arquivos, Quartus e cabo JTAG
  ./rt project build    compila o projeto do Quartus, sem gravar
  ./rt project flash <arquivo>.mif
                        grava o bitstream e um programa na placa
  ./rt project help     como rodar os testes e compilar um programa
                        seu
  O ./rt roda o riscv-tools na imagem dev_tools com o Quartus de
  /opt/altera_lite (outro caminho em QUARTUS_ROOT). Os arquivos ficam
  na pasta montada no contêiner, então continuam depois que ele
  termina.
"""

_EN = """\
Project '{name}' ready in {project}

Platform    {platform}
            (board {board})
Profile     {profile}
Memories    {memories}
Peripherals
{peripherals}

How to change the project
  Edit {platform}
  and run again, in the folder {repo}:
    riscv-tools generate-memory-map \\
      --platform {platform}
    riscv-tools check-memory-map \\
      --platform {platform}
  profile      block `core` (`xlen`, `base`, `extensions`); the Tools
               infer the profile of the matrix, and the valid names
               come from
               riscv-tools profiles \\
                 --spec Core/profiles/matrix.yaml --format names
               (Interrupts and the other extensions outside the matrix
               stay in the same `extensions` list)
  memories     `size` in `memory.instructions` and `memory.data`;
               keep `reserved` inside the data and the `flash`
               banks inside the instructions
  caches       `cache` (`size_bits`) of the `memory` segment
  peripherals  one `peripherals` block each (the order is the one of the
               indexes), with `base` (absolute
               address) and `size` (bytes of registers); the window
               is the smallest power of two, at least 16 bytes, and
               the base is aligned to it. A new external peripheral
               also goes in the `requires` of the board component in
               paths.yaml

Next steps (in the project folder, on the computer with Quartus)
  ./rt project doctor   checks files, Quartus and the JTAG cable
  ./rt project build    builds the Quartus project, no programming
  ./rt project flash <file>.mif
                        programs the bitstream and a program
  ./rt project help     how to run the tests and compile a program
                        of your own
  ./rt runs riscv-tools in the dev_tools image with the Quartus of
  /opt/altera_lite (another path in QUARTUS_ROOT). The files stay in
  the folder mounted in the container, so they outlive it.
"""


# Os próximos passos de um projeto simulado, no lugar dos da placa.
_ASIC = {
    "pt": (
        "Próximos passos",
        """Próximos passos (na pasta {repo}; um programa fica em
tests/c/<nome>/src.c)
  riscv-tools --root . asic check --platform {folder}/platform.yaml
  riscv-tools --config {folder}/config.yaml compile --emit mif
  riscv-tools --config {folder}/config.yaml sim
""",
    ),
    "en": (
        "Next steps",
        """Next steps (in the folder {repo}; a program lives in
tests/c/<name>/src.c)
  riscv-tools --root . asic check --platform {folder}/platform.yaml
  riscv-tools --config {folder}/config.yaml compile --emit mif
  riscv-tools --config {folder}/config.yaml sim
""",
    ),
}
_SIMULATION = {
    "pt": (
        "Próximos passos",
        """Próximos passos (na pasta {repo}; um programa fica em
tests/c/<nome>/src.c)
  riscv-tools --config {folder}/config.yaml compile --emit hex
  riscv-tools --config {folder}/config.yaml sim
  riscv-tools --config {folder}/config.yaml compile --emit mif
  riscv-tools --config {folder}/config.yaml spike-run
""",
    ),
    "en": (
        "Next steps",
        """Next steps (in the folder {repo}; a program lives in
tests/c/<name>/src.c)
  riscv-tools --config {folder}/config.yaml compile --emit hex
  riscv-tools --config {folder}/config.yaml sim
  riscv-tools --config {folder}/config.yaml compile --emit mif
  riscv-tools --config {folder}/config.yaml spike-run
""",
    ),
}


@dataclass(frozen=True)
class Summary:
    """O que a ajuda conta sobre um projeto recém-criado.

    Parameters
    ----------
    project : Path
        A pasta do projeto.
    repo : Path
        O espaço de trabalho.
    folder : Path
        Pasta da nova plataforma, a partir da raiz do repositório.
    board : str
        A placa do projeto.
    platform : dict of {str: Any}
        O novo `platform.yaml`, já interpretado.
    title : str or None
        O nome do projeto como foi digitado; None significa o nome da
        plataforma.
    """

    project: Path
    repo: Path
    folder: Path
    board: str
    platform: dict[str, Any]
    title: str | None = None


def _peripherals(platform: dict[str, Any]) -> str:
    """Lista os periféricos de uma plataforma com os endereços.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma, já interpretada.

    Returns
    -------
    str
        Uma linha por periférico, ou um hífen quando não há nenhum.
    """
    lines = [
        f"  {item['name']:<12} 0x{int(item['base']):08X}"
        for item in peripheral_list(platform)
        if "base" in item
    ]
    return "\n".join(lines) or "  -"


def _memories(platform: dict[str, Any]) -> str:
    """Descreve as duas memórias e as caches em uma linha.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma, já interpretada.

    Returns
    -------
    str
        Os tamanhos das regiões e o estado das caches.
    """
    sizes = [
        f"{r['name']} {size_text(int(evaluate(r['size'])))}"
        for r in platform["regions"]
        if r["name"] != "BOOT_MEMORY"
    ]
    memory = platform.get("memory", {})
    caches = [
        f"{name} "
        + (
            f"{memory[name]['size_bits']} bits"
            if memory.get(name, {}).get("enabled")
            else "off"
        )
        for name in ("icache", "dcache")
    ]
    return ", ".join([*sizes, *caches])


def _core(platform: dict[str, Any]) -> str:
    """Descreve o bloco `core` de uma plataforma em uma linha.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma, já interpretada.

    Returns
    -------
    str
        A base e as extensões, ou um hífen quando não há o bloco.
    """
    raw = platform.get("core")
    if not isinstance(raw, dict):
        return "-"
    core = cast(dict[str, Any], raw)
    base = core.get("base", "-")
    names = ", ".join(str(e) for e in core.get("extensions", []))
    return f"{base} + {names}" if names else str(base)


def render_help(language: str, summary: Summary) -> str:
    """Escreve a ajuda de um projeto recém-criado.

    Parameters
    ----------
    language : str
        `pt` ou `en`.
    summary : Summary
        O que contar sobre o projeto.

    Returns
    -------
    str
        O texto da ajuda.
    """
    platform = summary.platform
    text = (_PT if language == "pt" else _EN).format(
        name=summary.title or platform["platform"],
        project=summary.project,
        repo=summary.repo,
        folder=summary.folder,
        platform=summary.folder / "platform.yaml",
        board=summary.board,
        profile=_core(platform),
        memories=_memories(platform),
        peripherals=_peripherals(platform),
    )
    by_target = {"simulation": _SIMULATION, "asic": _ASIC}
    target = str(platform.get("target"))
    if target not in by_target:
        return text
    heading, steps = by_target[target]["pt" if language == "pt" else "en"]
    return text[: text.index(heading)] + steps.format(
        repo=summary.repo, folder=summary.folder
    )
