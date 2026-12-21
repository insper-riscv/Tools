"""Os subcomandos que extraem, geram e conferem arquivos IP-XACT."""

import argparse
import sys

from riscv_tools.cli.common import project_root
from riscv_tools.ipxact import core
from riscv_tools.ipxact.extract import extract
from riscv_tools.ipxact.model import ExtractError


def _fail(problems: list[str], label: str) -> None:
    """Imprime os problemas e sai com status 1 quando há algum."""
    if not problems:
        return
    for problem in problems:
        print(f"IPXACT {problem}", file=sys.stderr)
    print(f"{label}: {len(problems)} problem(s)", file=sys.stderr)
    sys.exit(1)


def cmd_ipxact_extract(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools ipxact extract`.

    Imprime os generics e as portas de toda entidade do repositório,
    como lidos do VHDL (veja ipxact.extract.extract). Não mexe em
    args.config.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.root.

    Returns
    -------
    None
        Imprime as entidades, sai com status 2 quando o GHDL recusa as
        fontes e com status 1 quando uma entidade usa uma construção sem
        forma IP-XACT.
    """
    try:
        extraction = extract(project_root(args))
    except ExtractError as error:
        print(f"ipxact extract: {error}", file=sys.stderr)
        sys.exit(2)
    for item in extraction.found:
        entity = item.entity
        print(f"{entity.name} ({item.component}, {entity.source})")
        for generic in entity.generics:
            print(f"  generic {generic.name} := {generic.default}")
        for port in entity.ports:
            limits = "".join(f"({a}:{b})" for a, b in port.vectors)
            print(
                f"  port {port.direction} {port.name} {port.type_name}{limits}"
            )
    _fail(
        [f"{name}: {why}" for name, why in extraction.failures.items()],
        "ipxact extract",
    )


def cmd_ipxact_generate(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools ipxact generate`.

    Escreve `ipxact/<name>.<version>.component.xml` para toda entidade
    do repositório e valida o que escreveu. Com `--check`, não escreve
    nada e falha quando um documento guardado difere do que o VHDL dá.
    Não mexe em args.config.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.check e args.root.

    Returns
    -------
    None
        Imprime o resultado e sai com status 1 em qualquer problema.
    """
    root = project_root(args)
    try:
        planned = core.plan(root)
    except ExtractError as error:
        print(f"ipxact generate: {error}", file=sys.stderr)
        sys.exit(2)
    _fail(planned.problems, "ipxact generate")
    if args.check:
        _fail(core.differences(root, planned.documents), "ipxact generate")
        print(f"ipxact OK: {len(planned.documents)} component(s) current")
        return
    names = core.write(root, planned.documents)
    _fail(core.validate(root), "ipxact generate")
    print(f"ipxact: wrote {len(names)} component(s) to {core.OUTPUT}/")


def cmd_ipxact_check(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools ipxact check`.

    Falha quando uma entidade não tem componente guardado ou o tem
    desatualizado, quando um documento guardado difere do VHDL ou quando
    a norma o recusa (o esquema e as regras de consistência semântica do
    anexo B). Não escreve nada nem mexe em args.config.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.root.

    Returns
    -------
    None
        Imprime o resultado e sai com status 1 em qualquer problema.
    """
    root = project_root(args)
    _fail(core.check(root), "ipxact check")
    print("ipxact OK")
