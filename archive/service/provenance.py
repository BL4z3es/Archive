"""Which client wrote a node (ADR-0026): the store, with the writer stamped on every version.

`attrs["written_by"]` is the client that made the node, `attrs["changed_by"]` the one that wrote
this version (from version 2 on). `archive.context.render` shows them. A caller cannot set them:
whatever `attrs` it passes, the two keys come from the stored node and from `writer`.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from typing import Any

from archive.contracts import LongTermStore, Node, Vector

WRITTEN_BY, CHANGED_BY = "written_by", "changed_by"


class StampedStore:
    """A `LongTermStore`; everything but the two node writes goes straight to the store inside.
    Used only from the daemon's worker thread, like the store itself."""

    def __init__(self, store: LongTermStore) -> None:
        self._store = store
        self.writer: str | None = None

    def __getattr__(self, name: str) -> Any:
        return getattr(self._store, name)

    @contextmanager
    def written_by(self, client: str) -> Iterator[None]:
        before, self.writer = self.writer, client
        try:
            yield
        finally:
            self.writer = before

    def _stamp(self, attrs: dict[str, Any], first: str | None, last: str | None) -> dict[str, Any]:
        out = {k: v for k, v in attrs.items() if k not in (WRITTEN_BY, CHANGED_BY)}
        if first is not None:
            out[WRITTEN_BY] = first
        if last is not None:
            out[CHANGED_BY] = last
        return out

    def add_node(self, node: Node, vector: Vector | None = None, **kw: Any) -> Node:
        node = replace(node, attrs=self._stamp(node.attrs, self.writer, None))
        return self._store.add_node(node, vector, **kw)

    def update_node(self, node_id: str, *, attrs: dict[str, Any] | None = None, **kw: Any) -> Node:
        cur = self._store.get_node(node_id)
        if cur is not None:  # else the store raises NotFound
            attrs = self._stamp(
                cur.attrs if attrs is None else attrs, cur.attrs.get(WRITTEN_BY), self.writer
            )
        return self._store.update_node(node_id, attrs=attrs, **kw)
