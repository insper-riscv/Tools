"""Regra library_900: só dois pacotes da biblioteca IEEE."""

from typing import override

from capstone_rule import LocalRule, VhdlFile, scan

ALLOWED = frozenset({"std_logic_1164", "numeric_std"})


class rule_library_900(LocalRule):
    """Permite só `std_logic_1164` e `numeric_std` da IEEE.

    Os pacotes `std_logic_arith`, `std_logic_unsigned` e
    `std_logic_signed` não fazem parte do padrão (CONTRIBUTING, seção
    1).
    """

    group = "library"
    number = "900"

    @override
    def find(self, vhdl_file: VhdlFile) -> list[tuple[int, str]]:
        """Relata cada `use ieee.<pacote>` de outro pacote.

        Parameters
        ----------
        vhdl_file : VhdlFile
            O arquivo que o VSG analisou.

        Returns
        -------
        list of tuple of int and str
            A linha e a mensagem de cada pacote não permitido.
        """
        found: list[tuple[int, str]] = []
        in_ieee = False
        for tok in scan(vhdl_file):
            if tok.kind == "use_clause.library_name":
                in_ieee = tok.value == "ieee"
            elif tok.kind == "use_clause.package_name" and in_ieee:
                if tok.value not in ALLOWED:
                    found.append(
                        (
                            tok.line,
                            f"O pacote ieee.{tok.value} não é permitido; "
                            "use só std_logic_1164 e numeric_std "
                            "(CONTRIBUTING, seção 1)",
                        )
                    )
                in_ieee = False
        return found
