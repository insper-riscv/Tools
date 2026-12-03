from typing import Any

class CommentedMap(dict[Any, Any]):
    def insert(self, pos: int, key: Any, value: Any) -> None: ...

class CommentedSeq(list[Any]):
    class _Format:
        def set_flow_style(self) -> None: ...

    fa: _Format
