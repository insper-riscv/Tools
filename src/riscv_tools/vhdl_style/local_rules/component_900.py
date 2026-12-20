"""Regra component_900: sem `component`, só instanciação direta."""

from pathlib import Path
from typing import override

import yaml
from capstone_rule import LocalRule, Tok, VhdlFile, is_code, scan

_INSTANCE_KEYWORD = "instantiated_unit.component_keyword"
_INSTANCE_NAME = "instantiated_unit.component_name"
_NAME_OF = {
    "component_declaration.component_keyword": (
        "component_declaration.identifier"
    ),
    _INSTANCE_KEYWORD: _INSTANCE_NAME,
}
_LIBRARY_KINDS = frozenset(
    {"logical_name_list.logical_name", "use_clause.library_name"}
)
VENDOR_PRIMITIVES = (
    Path(__file__).resolve().parent.parent / "vendor_primitives.yaml"
)
_MESSAGE = (
    "Não use `component`; instancie a entidade direto, "
    "`inst_x : entity work.x` (CONTRIBUTING, seção 1)"
)


def _vendor_libraries() -> dict[str, str]:
    """Lê as primitivas de fabricante que `component` pode nomear.

    Returns
    -------
    dict of str to str
        A biblioteca que cada primitiva exige, indexada pelo nome em
        minúsculas; vazia quando a primitiva não precisa de biblioteca.
    """
    data = yaml.safe_load(VENDOR_PRIMITIVES.read_text("utf-8"))
    return {
        str(item["name"]).lower(): str(
            item.get("requires_library", "")
        ).lower()
        for item in data["primitives"]
    }


def _use_at(code: list[Tok], index: int) -> tuple[int, str] | None:
    """Dá o componente a que um token se refere, quando abre um uso.

    Parameters
    ----------
    code : list of Tok
        Os tokens de código do arquivo.
    index : int
        A posição do token.

    Returns
    -------
    tuple of int and str or None
        A linha e o nome em minúsculas, ou None quando o token não abre
        uma declaração nem uma instância.
    """
    tok = code[index]
    if tok.kind in _NAME_OF:
        wanted = _NAME_OF[tok.kind]
        name = next((n.value for n in code[index:] if n.kind == wanted), "")
        return (tok.line, name)
    if tok.kind == _INSTANCE_NAME and code[index - 1].kind != (
        _INSTANCE_KEYWORD
    ):
        return (tok.line, tok.value)
    return None


def _uses(tokens: list[Tok]) -> list[tuple[int, str]]:
    """Lista cada uso de `component` no arquivo com o nome referido.

    Parameters
    ----------
    tokens : list of Tok
        Os tokens do arquivo.

    Returns
    -------
    list of tuple of int and str
        A linha e o nome do componente em minúsculas de cada declaração
        ou instância.
    """
    code = [tok for tok in tokens if is_code(tok)]
    found = (_use_at(code, index) for index in range(len(code)))
    return [use for use in found if use is not None]


class rule_component_900(LocalRule):
    """Proíbe `component`: a instância é `inst_x : entity work.x`.

    A regra não tem exceção para IP gerado (PLLs), que o repositório
    deixa fora da checagem no `paths.yaml`. A única exceção é uma
    primitiva de fabricante listada no `vendor_primitives.yaml`
    (`altsyncram`, `sld_virtual_jtag`, `sdram_platform_pll` e as macros
    ASIC `rom_1r`, `sram_1rw`, `sram_2rw` e `io_pad_bidir`), que não têm
    entidade visível ao VHDL, e, para as entradas que citam um
    `requires_library`, só num arquivo que a torne visível. A regra
    relata a instância escrita com o nome de um componente e sem
    `entity` (`inst_x : name port map`) quando o nome não está na lista;
    a instância de uma entidade nunca tem essa forma.
    """

    group = "component"
    number = "900"

    @override
    def find(self, vhdl_file: VhdlFile) -> list[tuple[int, str]]:
        """Relata declarações e instâncias de componente não permitidas.

        Parameters
        ----------
        vhdl_file : VhdlFile
            O arquivo que o VSG analisou.

        Returns
        -------
        list of tuple of int and str
            A linha e a mensagem de cada uso de `component`.
        """
        tokens = scan(vhdl_file)
        visible = {tok.value for tok in tokens if tok.kind in _LIBRARY_KINDS}
        vendor = _vendor_libraries()
        lines = sorted(
            {
                line
                for line, name in _uses(tokens)
                if name not in vendor
                or (vendor[name] and vendor[name] not in visible)
            }
        )
        return [(line, _MESSAGE) for line in lines]
