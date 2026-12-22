"""Compila uma única fonte C RISC-V em assembly legível (gcc -S).

Serve para inspecionar e depurar a geração de código, uma preocupação
distinta da de `compiler` (que liga um binário de teste completo para o
fluxo mif/hex/JTAG, não só uma unidade de tradução). Uma fonte .S já é
assembly e é copiada sem alteração.
"""

from pathlib import Path

from riscv_tools.compiler.build import optimize_flags, run_gcc
from riscv_tools.compiler.headers import EXT_RE, canonical_march
from riscv_tools.config_schema import IsaSection, ToolchainConfig


def c_to_asm(
    toolchain: ToolchainConfig,
    isa: IsaSection,
    c_file: Path,
    asm_path: Path,
    include_dir: Path,
) -> Path:
    """Compila uma única fonte C em assembly RISC-V.

    Uma fonte .S passa sem alteração.

    Parameters
    ----------
    toolchain : ToolchainConfig
        A seção `toolchain:` da configuração do projeto: precisa de
        `gcc` (nome do binário ou caminho completo). Não é usada se
        c_file já for assembly.
    isa : IsaSection
        A seção `isa:` da configuração do projeto, usada para converter
        o cabeçalho `// RV32_EXT:` de c_file numa string `-march=`. Não
        é usada se c_file já for assembly.
    c_file : Path
        Caminho da fonte (.c ou .S) a processar.
    asm_path : Path
        Onde gravar o arquivo assembly; o diretório dele é criado se não
        existir.
    include_dir : Path
        Passado como `-I`, onde está o `rv32_test.h`. Não é usado se
        c_file já for assembly.

    Returns
    -------
    Path
        asm_path, o arquivo assembly gravado.
    """
    asm_path.parent.mkdir(parents=True, exist_ok=True)

    if c_file.suffix == ".S":
        asm_path.write_text(c_file.read_text())
        return asm_path

    ext_match = EXT_RE.search(c_file.read_text())
    ext_csv = ext_match.group(1) if ext_match else ""
    march = canonical_march(isa, ext_csv)

    run_gcc(
        toolchain,
        [
            *optimize_flags(march),
            "-ffreestanding",
            "-nostdlib",
            f"-I{include_dir}",
            "-S",
            str(c_file),
            "-o",
            str(asm_path),
        ],
    )
    return asm_path
