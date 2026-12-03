from collections.abc import Mapping
from typing import Any, TextIO

class YAML:
    preserve_quotes: bool
    width: int
    def __init__(self) -> None: ...
    def indent(
        self,
        mapping: int | None = None,
        sequence: int | None = None,
        offset: int | None = None,
    ) -> None: ...
    def load(self, stream: str) -> Any: ...
    def dump(self, data: Mapping[Any, Any], stream: TextIO) -> None: ...

class YAMLError(Exception): ...
