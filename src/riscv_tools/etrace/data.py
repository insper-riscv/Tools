"""O trace de dados da E-Trace 2.1 (`te_data`).

Lê os formatos da extensão de acessos múltiplos e *compare-and-swap*
(cabeçalho `format` e `subformat`) e os da versão 2.0 (cabeçalho
`format` de 3 bits), que o modelo de referência grava. O corpo dos
pacotes é o mesmo.
"""

from typing import NamedTuple

from riscv_tools.etrace.fields import Fields
from riscv_tools.trace_common.events import DataAccess

_LOAD_STORE = 0
_MULTIPLE = 1
_ATOMIC_OR_CSR = 2
_SPLIT_DATA = 3
_CSR = 5
_ATOMIC = 6
_SPLIT_ATOMIC_DATA = 7
_CAS_FAILURE = 0b0111
_STORE_CONDITIONAL_FAILURE = 0b1111
_FIRST_ATOMIC = 0b1000
_CSR_SUBFORMATS = (0b0100, 0b0101, 0b0110)
# Códigos de `format` 0 a 3 da versão 2.0 são loads e stores.
_LEGACY_LOAD_STORES = 4
_LEGACY_STORE_CONDITIONAL = 7
# `diff`: 0 inteiro, 1 XOR, 3 diferença.
_XOR = 1
_DIFFERENCE = 3
_FULL_DATA = 2
# `addr[11:10]` = 11 é um CSR só de leitura, sem operando.
_READ_ONLY = 3


class DataLayout(NamedTuple):
    """Os tamanhos e opções do trace de dados.

    Parameters
    ----------
    address_width : int
        `daddress_width_p`.
    data_width : int
        `data_width_p`.
    format_width : int
        Bits do `format` da extensão; 0 só com loads e stores.
    size_width : int
        Bits do campo `size`.
    lrid_width : int
        Bits do identificador de load dividido; 0 sem divisão.
    legacy : bool
        Cabeçalho da versão 2.0.
    no_address : bool
        Só valores.
    no_data : bool
        Só endereços.
    full_daddress : bool
        Endereços sempre inteiros, qualquer que seja o `diff`.
    full_data : bool
        Valores sempre inteiros, qualquer que seja o `diff`.
    xlen : int
        Largura dos CSRs do hart, 32 ou 64.
    """

    address_width: int = 32
    data_width: int = 32
    format_width: int = 2
    size_width: int = 2
    lrid_width: int = 0
    legacy: bool = False
    no_address: bool = False
    no_data: bool = False
    full_daddress: bool = False
    full_data: bool = False
    xlen: int = 32


class _Header(NamedTuple):
    """O tipo de um pacote, nos dois cabeçalhos."""

    group: int
    subformat: int = 0


def _legacy_header(fields: Fields) -> _Header:
    """Lê o cabeçalho da versão 2.0 no vocabulário da extensão."""
    code = fields.take(3)
    if code < _LEGACY_LOAD_STORES:
        return _Header(_LOAD_STORE, code)
    if code == _CSR:
        kind = fields.take(2)
        if kind >= len(_CSR_SUBFORMATS):
            raise ValueError(f"reserved CSR subformat {kind}")
        return _Header(_ATOMIC_OR_CSR, _CSR_SUBFORMATS[kind])
    if code == _ATOMIC:
        kind = _FIRST_ATOMIC + fields.take(3)
        if kind == _FIRST_ATOMIC + _LEGACY_STORE_CONDITIONAL:
            kind = _STORE_CONDITIONAL_FAILURE
        return _Header(_ATOMIC_OR_CSR, kind)
    if code == _SPLIT_ATOMIC_DATA:
        raise ValueError("split atomic data is not supported")
    return _Header(_SPLIT_DATA)


def _header(fields: Fields, layout: DataLayout) -> _Header:
    """Lê o tipo do pacote."""
    if layout.legacy:
        return _legacy_header(fields)
    group = fields.take(layout.format_width)
    if group == _SPLIT_DATA:
        return _Header(_SPLIT_DATA)
    width = 4 if group == _ATOMIC_OR_CSR else 2
    return _Header(group, fields.take(width))


class DataDecoder:
    """Desfaz a compressão dos pacotes de dados.

    Parameters
    ----------
    layout : DataLayout
        Os tamanhos e opções.
    """

    def __init__(self, layout: DataLayout) -> None:
        self.layout = layout
        # Último endereço e valor de cada tamanho de acesso.
        self._addresses: dict[int, int] = {}
        self._values: dict[int, int] = {}
        # Loads pedidos à espera do dado, por identificador.
        self._pending: dict[int, int] = {}

    def reset(self) -> None:
        """Esquece os valores anteriores."""
        self._addresses.clear()
        self._values.clear()
        self._pending.clear()

    def _address(
        self, fields: Fields, size: int, difference: bool, shift: int
    ) -> int:
        """Lê o endereço e o guarda por tamanho."""
        found = fields.take(self.layout.address_width) << shift
        if difference and not self.layout.full_daddress:
            found += self._addresses.get(size, 0)
        found &= (1 << self.layout.address_width) - 1
        self._addresses[size] = found
        return found

    def _value(self, fields: Fields, size: int, width: int, diff: int) -> int:
        """Lê um valor e desfaz o XOR ou a diferença."""
        found = fields.take(width)
        if width and found >> (width - 1):
            found -= 1 << width
        if self.layout.full_data:
            diff = 0
        if diff == _XOR:
            found ^= self._values.get(size, 0)
        elif diff == _DIFFERENCE:
            found += self._values.get(size, 0)
        found &= (1 << (8 << size)) - 1
        self._values[size] = found
        return found

    def _operand(self, fields: Fields, width: int, mask_bits: int) -> int:
        """Lê um operando comprimido, com o sinal estendido."""
        found = fields.take(width)
        if width and found >> (width - 1):
            found -= 1 << width
        return found & ((1 << mask_bits) - 1)

    def _sized(self, fields: Fields, size: int, diff: int) -> int:
        """Lê `data_len` e o valor."""
        length = fields.take(size) if size else 0
        return self._value(fields, size, 8 * (length + 1), diff)

    def _load_store(
        self, fields: Fields, header: _Header
    ) -> DataAccess | None:
        """Lê um load ou store."""
        operation = "store" if header.subformat & 2 else "load"
        aligned = not header.subformat & 1
        size = fields.take(self.layout.size_width)
        shift = size if aligned else 0
        if self.layout.lrid_width and operation == "load":
            return self._request(fields, size, shift)
        if self.layout.no_address:
            diff = fields.take(2)
            width = self.layout.data_width
            value = self._value(fields, size, width, diff)
            return DataAccess(operation, None, value, 1 << size)
        if self.layout.no_data:
            difference = bool(fields.take(1))
            address = self._address(fields, size, difference, shift)
            return DataAccess(operation, address, None, 1 << size)
        diff = fields.take(2)
        value = self._sized(fields, size, 0 if diff == _FULL_DATA else diff)
        address = self._address(fields, size, diff != 0, shift)
        return DataAccess(operation, address, value, 1 << size)

    def _request(self, fields: Fields, size: int, shift: int) -> None:
        """Guarda o pedido de um load dividido."""
        identifier = fields.take(self.layout.lrid_width)
        difference = bool(fields.take(1))
        address = self._address(fields, size, difference, shift)
        self._pending[identifier] = address

    def _response(self, fields: Fields) -> DataAccess:
        """Lê a fase de dado de um load dividido."""
        size = fields.take(self.layout.size_width)
        identifier = fields.take(self.layout.lrid_width)
        response = fields.take(2)
        address = self._pending.pop(identifier, None)
        if not response:
            return DataAccess("load", address, None, 1 << size)
        diff = 0 if response == _FULL_DATA else response
        value = self._value(fields, size, self.layout.data_width, diff)
        return DataAccess("load", address, value, 1 << size)

    def _csr(self, fields: Fields) -> DataAccess:
        """Lê um acesso a CSR."""
        value = None
        # O CSR é um acesso de `xlen` bits: 2 bits de comprimento em
        # RV32 e 3 em RV64.
        size = (self.layout.xlen // 8).bit_length() - 1
        if not self.layout.no_data:
            diff = fields.take(2)
            raw = 0 if diff == _FULL_DATA else diff
            value = self._sized(fields, size, raw)
        else:
            fields.take(1)
        high = fields.take(6)
        operand = None
        if not self.layout.no_data and high >> 4 != _READ_ONLY:
            width = 8 * (fields.take(size) + 1)
            operand = self._operand(fields, width, self.layout.xlen)
        number = (high << 6) | fields.take(6)
        return DataAccess("csr", number, value, 0, operand)

    def _atomic(self, fields: Fields, header: _Header) -> DataAccess:
        """Lê uma atômica ou uma falha de *compare-and-swap*."""
        failed = header.subformat in (_CAS_FAILURE, _STORE_CONDITIONAL_FAILURE)
        operation = "cas-failure" if failed else "atomic"
        size = fields.take(self.layout.size_width)
        if self.layout.no_data:
            difference = bool(fields.take(1))
            address = self._address(fields, size, difference, size)
            return DataAccess(operation, address, None, 1 << size)
        diff = fields.take(2)
        raw = 0 if diff == _FULL_DATA else diff
        length = fields.take(size) if size else 0
        operand = self._operand(fields, 8 * (length + 1), 8 << size)
        value = None
        if self.layout.no_address:
            # Sem endereço o dado vem inteiro, sem `data_len`.
            if header.subformat != _CAS_FAILURE:
                width = self.layout.data_width
                value = self._value(fields, size, width, raw)
            return DataAccess(operation, None, value, 1 << size, operand)
        if header.subformat != _CAS_FAILURE:
            value = self._sized(fields, size, raw)
        address = self._address(fields, size, diff != 0, size)
        return DataAccess(operation, address, value, 1 << size, operand)

    def feed(self, value: int, bits: int) -> DataAccess | None:
        """Lê um pacote de dados.

        Parameters
        ----------
        value : int
            Os bits da carga.
        bits : int
            Quantos bits.

        Returns
        -------
        DataAccess or None
            O acesso; `None` no pedido de um load dividido.

        Raises
        ------
        ValueError
            O formato não é suportado.
        """
        fields = Fields(value, bits)
        header = _header(fields, self.layout)
        if header.group == _SPLIT_DATA:
            return self._response(fields)
        # O acesso múltiplo tem o mesmo corpo do load ou store.
        if header.group in (_LOAD_STORE, _MULTIPLE):
            return self._load_store(fields, header)
        if header.subformat in _CSR_SUBFORMATS:
            return self._csr(fields)
        if header.subformat < _CAS_FAILURE:
            raise ValueError(f"reserved subformat {header.subformat}")
        return self._atomic(fields, header)
