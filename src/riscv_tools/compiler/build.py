"""Compila uma fonte de teste bare-metal (.c ou .S) em binário plano."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

from riscv_tools.compiler.cxx import (
    CXX_STANDARD_FLAGS,
    cxx_enabled,
    cxx_flags,
    cxx_options,
    gxx_for,
    is_cxx_source,
    require_libstdcxx,
    without_cxx_only_flags,
)
from riscv_tools.compiler.headers import parse_header
from riscv_tools.libs_build.integration import library_flags
from riscv_tools.process import NO_LIMIT, allow_only, run_tool

_LIBC_FLAGS = {
    # Sem libc: um projeto que precise de malloc() e afins fornece os
    # seus (paths.syscalls). Seguro com qualquer toolchain, inclusive
    # uma baixada cuja libc.a embutida é de outra ABI (o release do
    # riscv-collab traz uma só, rv32imafdc/hard-float, inutilizável com
    # -mabi=ilp32).
    "none": ["-nostdlib"],
    # picolibc, para uma toolchain configurada com ela (o GCC_SETUP.md
    # de insper-riscv/Infra constrói uma para rv32i/ilp32). O
    # picolibc.specs liga --gc-sections, que descarta toda seção que o
    # linker script não mantém com KEEP nem alcança pela entrada, por
    # isso é desligado.
    "picolibc": ["--specs=picolibc.specs", "-Wl,--no-gc-sections"],
}


def libc_flags(toolchain_cfg: dict[str, Any]) -> list[str]:
    """Devolve as flags do gcc que escolhem a libc (toolchain.libc).

    Parameters
    ----------
    toolchain_cfg : dict of {str: Any}
        A seção `toolchain:` da configuração do projeto; `libc` é "none"
        (o padrão) ou "picolibc".

    Returns
    -------
    list of str
        As flags a pôr na linha de comando do gcc.

    Raises
    ------
    ValueError
        `libc` não é "none" nem "picolibc".
    """
    libc = str(toolchain_cfg.get("libc", "none"))
    if libc not in _LIBC_FLAGS:
        raise ValueError(
            f"toolchain.libc must be one of {sorted(_LIBC_FLAGS)}, "
            f"got {libc!r}"
        )
    return list(_LIBC_FLAGS[libc])


def _linker_script_flags(linker: Path | None) -> list[str]:
    """Devolve as flags do gcc que escolhem o linker script do projeto.

    Parameters
    ----------
    linker : Path or None
        O linker script do projeto, ou None para deixar com a toolchain.

    Returns
    -------
    list of str
        `-T <script>` mais `-L` para a pasta dele (o `INCLUDE` do ld só
        procura no cwd do processo e nas pastas de -L, NÃO na pasta do
        script que inclui), ou uma lista vazia.
    """
    if linker is None:
        return []
    return [f"-Wl,-L,{linker.parent}", "-T", str(linker)]


@dataclass(frozen=True)
class LinkSetup:
    """O que entra na ligação de um teste além do próprio teste.

    Attributes
    ----------
    crt0 : Path or None
        Caminho do crt0.S do projeto, compilado e ligado junto com o
        teste (o que também desliga os arquivos de startup da
        toolchain). None para usar o crt0 da toolchain.
    linker : Path or None
        Caminho do linker script do projeto, passado como `-T`. None
        para usar o da toolchain (picolibc.ld, que o driver do GCC
        acrescenta quando não vê `-T`).
    extra_sources : list of Path
        Fontes adicionais compiladas junto com o crt0 e o teste, antes
        do teste na linha de comando (por exemplo um bootloader
        compartilhado ligado num único ELF autocontido). Vazia por
        padrão.
    link_flags : list of str
        Argumentos extras do gcc postos antes das fontes (para esse ELF
        combinado: onde vão as seções da memória de boot, o símbolo de
        entrada). Vazia por padrão.
    """

    crt0: Path | None = None
    linker: Path | None = None
    extra_sources: list[Path] = field(default_factory=list[Path])
    link_flags: list[str] = field(default_factory=list[str])


@dataclass(frozen=True)
class BuildSetup:
    """As configurações de build comuns a todos os testes do projeto.

    Attributes
    ----------
    toolchain_cfg : dict of {str: Any}
        A seção `toolchain:` da configuração do projeto; precisa de
        `gcc` e `objcopy` (nomes de binário ou caminhos completos).
        `specs`, quando definido, tem de ser um caminho que se resolve a
        partir do diretório atual (a CLI o torna absoluto).
    isa_cfg : dict of {str: Any}
        A seção `isa:` da configuração do projeto, repassada a
        headers.parse_header.
    default_timeout_seconds : float
        Timeout usado se um teste não tem o cabeçalho
        `// RV32_TIMEOUT_S:`, repassado a headers.parse_header.
    include_dir : Path
        Passado como `-I`, onde está o `rv32_test.h`.
    include_dirs : list of Path
        Mais pastas de `-I`, depois de `include_dir` (os cabeçalhos de
        uma biblioteca que o projeto constrói, como um kernel de RTOS).
        Vazia por padrão.
    link : LinkSetup
        Arquivo de startup, linker script e entradas extras da ligação.
        Os padrões usam os da própria toolchain.
    """

    toolchain_cfg: dict[str, Any]
    isa_cfg: dict[str, Any]
    default_timeout_seconds: float
    include_dir: Path
    include_dirs: list[Path] = field(default_factory=list[Path])
    link: LinkSetup = field(default_factory=LinkSetup)


def abi_for(march: str) -> str:
    """Escolhe a ABI que acompanha um valor de `-march`.

    Parameters
    ----------
    march : str
        O valor de `-march` (ver headers.canonical_march).

    Returns
    -------
    str
        `ilp32e` para a base RV32E (16 registradores), `ilp32` caso
        contrário.
    """
    return "ilp32e" if march.startswith("rv32e") else "ilp32"


#: Flags de todo fonte C: a ISO/IEC 9899:2024 (C23) com as extensões do
#: GCC (gnu23) e todo aviso como erro.
C_STANDARD_FLAGS = ["-std=gnu23", "-Wall", "-Wextra", "-Werror"]


def optimize_flags(march: str, cxx: bool = False) -> list[str]:
    """Devolve as flags do gcc que escolhem ISA, ABI, -Os e GNU23.

    Parameters
    ----------
    march : str
        O valor de `-march` (ver headers.canonical_march).
    cxx : bool
        True para uma fonte C++, que segue `CXX_STANDARD_FLAGS`.

    Returns
    -------
    list of str
        As flags comuns a toda compilação de uma fonte de teste,
        terminando com `C_STANDARD_FLAGS` (ou `CXX_STANDARD_FLAGS`).
    """
    return [
        f"-march={march}",
        f"-mabi={abi_for(march)}",
        "-Os",
        "-g",
        *(CXX_STANDARD_FLAGS if cxx else C_STANDARD_FLAGS),
    ]


def c_flags(toolchain_cfg: dict[str, Any]) -> list[str]:
    """Lê `toolchain.cflags`, as flags das fontes C e assembly.

    Parameters
    ----------
    toolchain_cfg : dict of {str: Any}
        A seção `toolchain:` da configuração do projeto.

    Returns
    -------
    list of str
        As flags, como `-DCONFIG_X=1`, na ordem em que foram escritas
        (vazia quando ausente). Elas vão para a compilação de toda fonte
        C e assembly de um teste: o teste e `paths.sources`. O teste C++
        em si recebe `cxx_options`, e a memória de boot, a listagem de C
        para assembly e o programador da NOR não recebem nenhuma das
        duas.

    Raises
    ------
    ValueError
        `cflags` não é uma lista de strings.
    """
    flags = cast("object", toolchain_cfg.get("cflags") or [])
    if not isinstance(flags, list) or not all(
        isinstance(flag, str) for flag in cast("list[object]", flags)
    ):
        raise ValueError("toolchain.cflags must be a list of strings")
    return list(cast("list[str]", flags))


def include_flags(setup: BuildSetup) -> list[str]:
    """Dá as flags `-I` de um projeto.

    Parameters
    ----------
    setup : BuildSetup
        As configurações de build; usa `include_dir` e `include_dirs`.

    Returns
    -------
    list of str
        `-I` para `include_dir`, depois um para cada item de
        `include_dirs`.
    """
    return [
        f"-I{folder}" for folder in (setup.include_dir, *setup.include_dirs)
    ]


def run_gcc(toolchain_cfg: dict[str, Any], args: list[str]) -> None:
    """Executa o gcc do projeto com args, levantando exceção se falhar.

    Parameters
    ----------
    toolchain_cfg : dict of {str: Any}
        A seção `toolchain:` da configuração do projeto; precisa de
        `gcc`.
    args : list of str
        Tudo o que vem depois do binário do gcc na linha de comando.

    Raises
    ------
    subprocess.CalledProcessError
        O gcc saiu com código diferente de zero.
    """
    run_tool(
        [str(toolchain_cfg["gcc"]), *args],
        check=True,
        allowed=allow_only(toolchain_cfg["gcc"]),
        timeout=NO_LIMIT,
    )


def elf_to_bin(toolchain_cfg: dict[str, Any], elf: Path, bin_: Path) -> None:
    """Grava o conteúdo carregável de um ELF como binário plano.

    Parameters
    ----------
    toolchain_cfg : dict of {str: Any}
        A seção `toolchain:` da configuração do projeto; precisa de
        `objcopy`.
    elf : Path
        ELF já ligado a converter.
    bin_ : Path
        Caminho onde gravar o binário plano (sobrescrito se existir).

    Raises
    ------
    subprocess.CalledProcessError
        O `objcopy` falhou.
    """
    run_tool(
        [str(toolchain_cfg["objcopy"]), "-O", "binary", str(elf), str(bin_)],
        check=True,
        allowed=allow_only(toolchain_cfg["objcopy"]),
        timeout=NO_LIMIT,
    )


def compile_test(
    setup: BuildSetup, c_file: Path, name: str, build_dir: Path
) -> tuple[Path, str, str, float]:
    """Compila um teste bare-metal (.c ou .S) num binário plano.

    Com `toolchain.specs`, o teste é um programa hospedado, ligado por
    `--specs=<file>` contra o crt0 e o linker script da própria
    toolchain, então crt0 e linker são None. Sem ele, o crt0 e o linker
    script do próprio projeto entram na ligação.

    Parameters
    ----------
    setup : BuildSetup
        As configurações de build comuns a todos os testes do projeto.
    c_file : Path
        Caminho da fonte do teste (.c ou .S) a compilar.
    name : str
        Nome deste teste, usado no nome base do .elf/.bin de saída, que
        não é necessariamente c_file.stem, já que toda fonte de teste se
        chama por convenção `src.c`/`src.S` dentro de sua própria pasta
        <c_dir|asm_dir>/<name>/ (ver a descoberta de testes em cli.py).
    build_dir : Path
        Diretório onde gravar o .elf/.bin (criado se não existir).

    Returns
    -------
    tuple of (Path, str, str, float)
        Uma tupla (bin_path, march, kind, timeout_s): o caminho do .bin
        plano produzido (build_dir/<name>.bin) e o march/kind/timeout_s
        obtidos dos comentários de cabeçalho de c_file (ver
        headers.parse_header).
    """
    toolchain_cfg = setup.toolchain_cfg
    crt0 = setup.link.crt0
    march, kind, timeout_s = parse_header(
        setup.isa_cfg, setup.default_timeout_seconds, c_file.read_text()
    )

    build_dir.mkdir(parents=True, exist_ok=True)
    elf = build_dir / f"{name}.elf"
    bin_ = build_dir / f"{name}.bin"

    cxx = is_cxx_source(c_file)
    runtime_flags = _runtime_flags(toolchain_cfg, march, setup.link, cxx)
    # O driver g++ tomaria um arquivo .c por C++, então as fontes C e
    # assembly de um teste C++ são compiladas à parte, como C.
    sources = (
        _compile_extras(
            setup, march, runtime_flags, build_dir / f"{name}.extras"
        )
        if cxx
        else [str(p) for p in setup.link.extra_sources]
    )

    run_gcc(
        {**toolchain_cfg, "gcc": gxx_for(toolchain_cfg)}
        if cxx
        else toolchain_cfg,
        [
            *optimize_flags(march, cxx),
            *(cxx_options(toolchain_cfg) if cxx else c_flags(toolchain_cfg)),
            *runtime_flags,
            # Arquivo de startup próprio: os da toolchain são omitidos.
            *(["-nostartfiles"] if crt0 is not None else []),
            *include_flags(setup),
            *_linker_script_flags(setup.link.linker),
            # Um teste de memória é conferido pelo vetor `results`, que
            # ele pode só declarar (um teste que só confere se o .bss
            # está zerado nunca o lê). O linker script da toolchain
            # descarta seções sem referência (--gc-sections), então o
            # símbolo é marcado como necessário para mantê-lo.
            *(
                ["-Wl,--undefined=results"]
                if kind == "memory" and c_file.suffix != ".S"
                else []
            ),
            *setup.link.link_flags,
            *([str(crt0)] if crt0 is not None else []),
            *sources,
            str(c_file),
            "-o",
            str(elf),
        ],
    )
    elf_to_bin(toolchain_cfg, elf, bin_)
    return bin_, march, kind, timeout_s


def cxx_to_asm(setup: BuildSetup, cxx_file: Path, asm_path: Path) -> Path:
    """Compila uma fonte de teste C++ em assembly legível (`g++ -S`).

    As flags são as da compilação do teste em `compile_test`, sem a
    ligação, para que os cabeçalhos da libc e da `libstdc++` sejam os
    mesmos.

    Parameters
    ----------
    setup : BuildSetup
        As configurações de build do projeto.
    cxx_file : Path
        A fonte `.cc` ou `.cpp`.
    asm_path : Path
        Onde gravar o assembly; o diretório é criado se não existir.

    Returns
    -------
    Path
        asm_path, o arquivo gravado.
    """
    toolchain_cfg = setup.toolchain_cfg
    march = parse_header(
        setup.isa_cfg, setup.default_timeout_seconds, cxx_file.read_text()
    )[0]
    runtime_flags = _runtime_flags(toolchain_cfg, march, setup.link, True)
    asm_path.parent.mkdir(parents=True, exist_ok=True)
    run_gcc(
        {**toolchain_cfg, "gcc": gxx_for(toolchain_cfg)},
        [
            *optimize_flags(march, True),
            *cxx_options(toolchain_cfg),
            *runtime_flags,
            *include_flags(setup),
            "-S",
            str(cxx_file),
            "-o",
            str(asm_path),
        ],
    )
    return asm_path


def _runtime_flags(
    toolchain_cfg: dict[str, Any], march: str, link: LinkSetup, cxx: bool
) -> list[str]:
    """Devolve as flags de runtime, com as bibliotecas geradas primeiro.

    Parameters
    ----------
    toolchain_cfg : dict of {str: Any}
        A seção `toolchain:` da configuração do projeto.
    march : str
        O valor de `-march` do teste.
    link : LinkSetup
        O arquivo de startup e o linker script do projeto, se houver.
    cxx : bool
        True quando o teste é uma fonte C++.

    Returns
    -------
    list of str
        As opções das bibliotecas geradas sob demanda (`libs_cache`),
        que vêm antes das da imagem, e depois as flags de
        `_image_runtime_flags`. Uma ligação sem biblioteca C não precisa
        de nenhuma biblioteca gerada.
    """
    uses_libc = cxx or bool(toolchain_cfg.get("specs"))
    uses_libc = uses_libc or toolchain_cfg.get("libc") == "picolibc"
    libs = (
        library_flags(toolchain_cfg, march, abi_for(march), cxx)
        if uses_libc
        else []
    )
    return [
        *libs,
        *_image_runtime_flags(toolchain_cfg, march, link, cxx, bool(libs)),
    ]


def _image_runtime_flags(
    toolchain_cfg: dict[str, Any],
    march: str,
    link: LinkSetup,
    cxx: bool,
    generated: bool,
) -> list[str]:
    """Devolve as flags que escolhem o runtime com que o teste liga.

    Parameters
    ----------
    toolchain_cfg : dict of {str: Any}
        A seção `toolchain:` da configuração do projeto.
    march : str
        O valor de `-march` do teste.
    link : LinkSetup
        O arquivo de startup e o linker script do projeto, se houver.
    cxx : bool
        True quando o teste é uma fonte C++.
    generated : bool
        True quando as bibliotecas do teste vêm do cache, de modo que a
        imagem não precisa ter uma `libstdc++` para a variante dele.

    Returns
    -------
    list of str
        `--specs=<file>` com `toolchain.specs`; para C++ sem ele, as
        flags da picolibc de `cxx_flags`; caso contrário,
        `-ffreestanding` e as flags de `libc_flags`.

    Raises
    ------
    ValueError
        Uma fonte C++ sem `toolchain.cxx: true`, ou com o `crt0` do
        próprio projeto (ele deixaria de fora os objetos que registram
        os quadros de unwind).
    CxxLibraryMissingError
        A toolchain não tem `libstdc++` para a variante do teste.
    """
    specs = toolchain_cfg.get("specs")
    if cxx:
        if not cxx_enabled(toolchain_cfg):
            raise ValueError("a C++ source needs toolchain.cxx: true")
        if link.crt0 is not None:
            raise ValueError(
                "C++ cannot use paths.crt0: the startup of the toolchain "
                "registers the unwind frames"
            )
        if not generated:
            require_libstdcxx(toolchain_cfg, march, abi_for(march))
    # Um arquivo specs descreve uma plataforma hospedada: main() retorna
    # ao crt0, que chama exit(), então o compilador não pode ouvir que o
    # programa é freestanding (isso também tira o return 0 implícito de
    # main).
    if specs:
        return [f"--specs={specs}"]
    if cxx:
        return cxx_flags(toolchain_cfg, own_linker=link.linker is not None)
    return ["-ffreestanding", *libc_flags(toolchain_cfg)]


def _compile_extras(
    setup: BuildSetup,
    march: str,
    runtime_flags: list[str],
    out_dir: Path,
) -> list[str]:
    """Compila em objetos, como C, as fontes extras de um teste C++.

    Parameters
    ----------
    setup : BuildSetup
        As configurações de build; `link.extra_sources` é o que se
        compila.
    march : str
        O valor de `-march` do teste.
    runtime_flags : list of str
        As flags de runtime do teste.
    out_dir : Path
        Diretório dos objetos (criado se não existir).

    Returns
    -------
    list of str
        Os arquivos objeto, na ordem das fontes.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    objects: list[str] = []
    for index, source in enumerate(setup.link.extra_sources):
        obj = out_dir / f"{index}-{source.stem}.o"
        run_gcc(
            setup.toolchain_cfg,
            [
                *optimize_flags(march),
                # Os cabeçalhos de C++ gerados não entram numa fonte C.
                *[f for f in runtime_flags if not f.startswith("-isystem")],
                *without_cxx_only_flags(c_flags(setup.toolchain_cfg)),
                *include_flags(setup),
                *without_cxx_only_flags(setup.link.link_flags),
                "-c",
                str(source),
                "-o",
                str(obj),
            ],
        )
        objects.append(str(obj))
    return objects


def elf_to_verilog_hex(
    toolchain_cfg: dict[str, Any], elf: Path, hex_path: Path
) -> None:
    """Grava o conteúdo carregável de um ELF como hex no estilo Verilog.

    Usa `objcopy -O verilog` com uma palavra de 32 bits por entrada. O
    arquivo tem uma linha `@<endereço de palavra>` sempre que a imagem
    começa ou salta, então um programa ligado acima do endereço 0
    mantém seu endereço de palavra real e não precisa de preenchimento
    com zeros no início; quatro palavras dividem uma linha.

    Parameters
    ----------
    toolchain_cfg : dict of {str: Any}
        A seção `toolchain:` da configuração do projeto; precisa de
        `objcopy`.
    elf : Path
        ELF já ligado a converter.
    hex_path : Path
        Caminho onde gravar o arquivo hex (sobrescrito se existir).

    Returns
    -------
    None

    Raises
    ------
    subprocess.CalledProcessError
        O `objcopy` falhou.
    """
    run_tool(
        [
            str(toolchain_cfg["objcopy"]),
            "-O",
            "verilog",
            "--verilog-data-width=4",
            str(elf),
            str(hex_path),
        ],
        check=True,
        allowed=allow_only(toolchain_cfg["objcopy"]),
        timeout=NO_LIMIT,
    )
