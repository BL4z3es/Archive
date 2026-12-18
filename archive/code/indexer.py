"""Code memos: one long-term node per file, class and function (ADR-0018).

No file contents are stored. A node holds the signature, the first docstring
paragraph and a memo the agent writes (`write_memo`). Ids are stable:

    code:<repo>:<path>                file      (attrs.type = "file")
    code:<repo>:<path>:<qualname>     class     (attrs.type = "class")
                                      function  (attrs.type = "function")

Re-indexing (R4, never forget): unchanged code is skipped; changed code gets a
new node version (the memo is kept and marked `memo_stale`); code that is gone
gets `removed: true`. Edges: `defined in` (item -> file), `method of`
(method -> class), `calls` (best-effort name match inside the repository).
Python is parsed with the stdlib `ast`; other languages get nodes only through
`write_memo`.
"""

from __future__ import annotations

import ast
import hashlib
import os
import time
import uuid
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from archive.contracts import Edge, Embedder, LongTermStore, Node, NodeKind

PREFIX = "code"
EXCLUDE_DIRS = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "env",
        "venv",
        ".venv",
        "node_modules",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        "build",
        "dist",
        "site-packages",
    }
)
EXCLUDE_PATHS = frozenset({"evals/data"})  # public benchmark data (R12)
MAX_FILES = 5_000
MAX_SIGNATURE = 240
MAX_DOC = 400
EMBED_BATCH = 64
CALL_WEIGHT = 0.5


@dataclass(slots=True)
class IndexReport:
    repo: str
    root: str
    files: int = 0
    added: int = 0
    revised: int = 0
    unchanged: int = 0
    removed: int = 0
    edges: int = 0
    errors: list[str] = field(default_factory=list)
    truncated: bool = False
    seconds: float = 0.0

    def summary(self) -> str:
        parts = [
            f"indexed {self.files} files of {self.repo}",
            f"added {self.added}",
            f"revised {self.revised}",
            f"unchanged {self.unchanged}",
            f"removed {self.removed}",
            f"new edges {self.edges}",
            f"{self.seconds:.1f}s",
        ]
        if self.truncated:
            parts.append(f"stopped at {MAX_FILES} files")
        if self.errors:
            parts.append(f"{len(self.errors)} files not parsed: {', '.join(self.errors[:5])}")
        return "; ".join(parts)


@dataclass(slots=True)
class _Item:
    id: str
    type: str  # file | class | function
    label: str
    path: str
    qualname: str
    lineno: int
    signature: str
    doc: str
    src_sha: str
    parent: str | None  # class id for methods
    calls: tuple[str, ...] = ()


# ----------------------------------------------------------------- locating
def find_root(path: Path) -> Path:
    """The nearest ancestor with a `.git` entry, else the directory itself."""
    start = path if path.is_dir() else path.parent
    for cand in (start, *start.parents):
        if (cand / ".git").exists():
            return cand
    return start


def code_id(repo: str, path: str, qualname: str = "") -> str:
    return f"{PREFIX}:{repo}:{path}" + (f":{qualname}" if qualname else "")


def _rel(root: Path, path: Path) -> str:
    return PurePosixPath(path.resolve().relative_to(root.resolve())).as_posix()


def _python_files(root: Path, target: Path) -> Iterator[Path]:
    if target.is_file():
        if target.suffix == ".py":
            yield target
        return
    for dirpath, dirnames, filenames in os.walk(target):
        here = Path(dirpath)
        keep = []
        for d in sorted(dirnames):
            rel = _rel(root, here / d)
            if d in EXCLUDE_DIRS or d.startswith(".") or rel in EXCLUDE_PATHS:
                continue
            keep.append(d)
        dirnames[:] = keep
        for name in sorted(filenames):
            if name.endswith(".py"):
                yield here / name


# ------------------------------------------------------------------ parsing
def _first_paragraph(doc: str | None) -> str:
    if not doc:
        return ""
    para = doc.strip().split("\n\n", 1)[0]
    text = " ".join(line.strip() for line in para.splitlines())
    return text[:MAX_DOC]


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _signature(node: ast.AST) -> str:
    if isinstance(node, ast.ClassDef):
        bases = ", ".join(ast.unparse(b) for b in node.bases)
        sig = f"class {node.name}({bases})" if bases else f"class {node.name}"
    else:
        assert isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
        ret = f" -> {ast.unparse(node.returns)}" if node.returns is not None else ""
        sig = f"{prefix} {node.name}({ast.unparse(node.args)}){ret}"
    return sig if len(sig) <= MAX_SIGNATURE else sig[: MAX_SIGNATURE - 3] + "..."


def _called_names(node: ast.AST) -> tuple[str, ...]:
    """Plain calls `f()` / `Cls()` as "f", and `self.m()` / `cls.m()` as "self.m".

    Other attribute calls (`os.environ.get()`) are left out: matching them by method
    name alone links unrelated code."""
    names: set[str] = set()
    stack = list(ast.iter_child_nodes(node))
    while stack:
        cur = stack.pop()
        if isinstance(cur, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            continue  # nested definitions are their own items
        if isinstance(cur, ast.Call):
            fn = cur.func
            if isinstance(fn, ast.Name):
                names.add(fn.id)
            elif (
                isinstance(fn, ast.Attribute)
                and isinstance(fn.value, ast.Name)
                and fn.value.id in ("self", "cls")
            ):
                names.add(f"self.{fn.attr}")
        stack.extend(ast.iter_child_nodes(cur))
    return tuple(sorted(names))


def parse_file(repo: str, rel: str, source: str) -> list[_Item]:
    """Items of one Python file: the file first, then definitions in source order."""
    tree = ast.parse(source)
    file_id = code_id(repo, rel)
    items = [
        _Item(file_id, "file", rel, rel, "", 1, "", _first_paragraph(ast.get_docstring(tree)),
              _sha(source), None)
    ]  # fmt: skip

    def walk(body: Iterable[ast.stmt], prefix: str, parent: str | None) -> None:
        for node in body:
            if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                continue
            qual = f"{prefix}{node.name}"
            seg = ast.get_source_segment(source, node) or ast.dump(node)
            is_class = isinstance(node, ast.ClassDef)
            item = _Item(
                code_id(repo, rel, qual),
                "class" if is_class else "function",
                qual,
                rel,
                qual,
                node.lineno,
                _signature(node),
                _first_paragraph(ast.get_docstring(node)),
                _sha(seg),
                parent,
                () if is_class else _called_names(node),
            )
            items.append(item)
            walk(node.body, f"{qual}.", item.id if is_class else parent)

    walk(tree.body, "", None)
    return items


# --------------------------------------------------------------- node text
def compose_text(type_: str, path: str, signature: str, doc: str, memo: str) -> str:
    head = signature if signature else f"{type_} {path}"
    lines = [f"{head} (in {path})" if signature else head]
    if doc:
        lines.append(f"Doc: {doc}")
    if memo:
        lines.append(f"Memo: {memo}")
    return "\n".join(lines)


def _attrs(item: _Item, repo: str, memo: str, stale: bool) -> dict[str, Any]:
    attrs: dict[str, Any] = {
        "type": item.type,
        "repo": repo,
        "path": item.path,
        "qualname": item.qualname,
        "lineno": item.lineno,
        "signature": item.signature,
        "doc": item.doc,
        "src_sha": item.src_sha,
        "language": "python",
    }
    if memo:
        attrs["memo"] = memo
        attrs["memo_stale"] = stale
    return attrs


def _new_edge_id() -> str:
    return f"e{uuid.uuid4().hex[:12]}"


def _ensure_edge(store: LongTermStore, src: str, relation: str, dst: str, weight: float) -> bool:
    for e in store.edges_of(src, "out"):
        if e.dst == dst and e.relation == relation:
            return False
    store.add_edge(Edge(_new_edge_id(), src, dst, relation, weight))
    return True


# ------------------------------------------------------------------ indexing
def index_path(
    store: LongTermStore,
    embedder: Embedder,
    path: str | os.PathLike,
    *,
    repo: str | None = None,
    run: Callable[[Callable[[], None]], object] = lambda fn: fn(),
) -> IndexReport:
    """Index Python code under `path` (a file or a directory) into `store`.

    Parsing touches no store. Store work runs in steps of EMBED_BATCH items, each
    through `run(step)`: the daemon passes its worker queue, so other agents' calls
    run between the steps of a long index."""
    target = Path(path).expanduser().resolve()
    if not target.exists():
        raise FileNotFoundError(str(target))
    root = find_root(target)
    repo = repo or root.name
    sources: list[tuple[str, str | None]] = []
    truncated = False
    for i, file in enumerate(_python_files(root, target)):
        if i >= MAX_FILES:
            truncated = True
            break
        try:
            sources.append((_rel(root, file), file.read_text(encoding="utf-8")))
        except (UnicodeDecodeError, ValueError):
            sources.append((_rel(root, file), None))
    scope = _rel(root, target) if target != root else ""
    report = index_sources(
        store, embedder, repo, sources, where=str(root), scope=scope,
        exists=lambda rel: (root / rel).exists(), run=run,
    )  # fmt: skip
    report.truncated = report.truncated or truncated
    return report


def index_sources(
    store: LongTermStore,
    embedder: Embedder,
    repo: str,
    sources: Iterable[tuple[str, str | None]],
    *,
    where: str = "",
    scope: str = "",
    exists: Callable[[str], bool] = lambda rel: True,
    run: Callable[[Callable[[], None]], object] = lambda fn: fn(),
) -> IndexReport:
    """Index Python sources given as (repository-relative path, text) pairs.

    `index_path` reads them from disk; `code_index_files` (T-131) receives them from a
    client whose files the server cannot see. A text of None counts as unreadable.
    Code gone from a parsed file is marked removed; a whole file is marked removed only
    when `exists(rel)` says it is gone (a client sending batches cannot say that)."""
    t0 = time.perf_counter()
    report = IndexReport(repo, where or repo)
    items: list[_Item] = []
    seen_files: list[str] = []
    for i, (rel, source) in enumerate(sources):
        if i >= MAX_FILES:
            report.truncated = True
            break
        try:
            if source is None:
                raise ValueError(rel)
            items.extend(parse_file(repo, rel, source))
        except (SyntaxError, ValueError):
            report.errors.append(rel)
            continue
        seen_files.append(rel)
    report.files = len(seen_files)

    # write nodes: new ones and changed ones are embedded, one batch per step
    def write_nodes(batch: list[_Item]) -> None:
        pending: list[tuple[Node, Node | None]] = []
        for item in batch:
            cur = store.get_node(item.id)
            if cur is not None and cur.attrs.get("src_sha") == item.src_sha:
                if cur.attrs.get("removed"):
                    attrs = dict(cur.attrs)
                    attrs.pop("removed", None)
                    store.update_node(item.id, attrs=attrs)
                    report.revised += 1
                else:
                    report.unchanged += 1
                continue
            memo = str(cur.attrs.get("memo", "")) if cur is not None else ""
            text = compose_text(item.type, item.path, item.signature, item.doc, memo)
            node = Node(item.id, NodeKind.ENTITY, item.label, text, "en",
                        _attrs(item, repo, memo, bool(memo)))  # fmt: skip
            pending.append((node, cur))
        if not pending:
            return
        vectors = embedder.embed([n.embed_text() for n, _ in pending])
        for (node, cur), vec in zip(pending, vectors, strict=True):
            if cur is None:
                store.add_node(node, vec)
                report.added += 1
            else:
                store.update_node(
                    node.id, label=node.label, text=node.text, attrs=node.attrs, vector=vec
                )
                report.revised += 1

    for start in range(0, len(items), EMBED_BATCH):
        chunk = items[start : start + EMBED_BATCH]
        run(lambda chunk=chunk: write_nodes(chunk))

    # edges: structure, then calls resolved by name inside this scan
    top: dict[str, list[_Item]] = {}  # module-level functions and classes by name
    by_qual: dict[tuple[str, str], _Item] = {}
    for item in items:
        if item.type != "file":
            by_qual[(item.path, item.qualname)] = item
            if "." not in item.qualname:
                top.setdefault(item.qualname, []).append(item)

    def write_edges(batch: list[_Item]) -> None:
        for item in batch:
            if item.type == "file":
                continue
            file_id = code_id(repo, item.path)
            report.edges += _ensure_edge(store, item.id, "defined in", file_id, 1.0)
            if item.parent is not None:
                report.edges += _ensure_edge(store, item.id, "method of", item.parent, 1.0)
            owner = item.qualname.rsplit(".", 1)[0] if item.parent is not None else None
            for name in item.calls:
                if name.startswith("self."):
                    hit = by_qual.get((item.path, f"{owner}.{name[5:]}")) if owner else None
                    pick = [hit] if hit is not None else []
                else:
                    cands = top.get(name, [])
                    same_file = [c for c in cands if c.path == item.path]
                    pick = same_file if same_file else cands
                if len(pick) == 1 and pick[0].id != item.id:
                    report.edges += _ensure_edge(store, item.id, "calls", pick[0].id, CALL_WEIGHT)

    for start in range(0, len(items), 4 * EMBED_BATCH):
        chunk = items[start : start + 4 * EMBED_BATCH]
        run(lambda chunk=chunk: write_edges(chunk))

    # code that is gone (inside the scanned scope) is marked, never deleted (R4)
    def mark_removed() -> None:
        live = {item.id for item in items}
        parsed = set(seen_files)
        for nid in store.node_ids([NodeKind.ENTITY]):
            if not nid.startswith(f"{PREFIX}:{repo}:") or nid in live:
                continue
            node = store.get_node(nid)
            if node is None or node.attrs.get("removed") or node.attrs.get("language") != "python":
                continue
            path_ = str(node.attrs.get("path", ""))
            in_scope = not scope or path_ == scope or path_.startswith(f"{scope}/")
            if not in_scope or (path_ in report.errors):
                continue
            if path_ in parsed or not exists(path_):  # def gone, or file gone
                store.update_node(nid, attrs={**node.attrs, "removed": True})
                report.removed += 1

    run(mark_removed)

    report.seconds = time.perf_counter() - t0
    return report


MAX_SENT_FILES = 200
MAX_SENT_BYTES = 3 * 1024 * 1024


def parse_index_files(repo: Any, files: Any) -> tuple[str, list[tuple[str, str | None]]]:
    """Check `code_index_files` arguments: a plain repo name and relative .py paths."""
    name = str(repo or "").strip()
    if not name or len(name) > 100 or any(c in name for c in "/\\:") or name in (".", ".."):
        raise ValueError("repo must be a plain name like 'Archive'")
    if not isinstance(files, list) or not files:
        raise ValueError("files must be a non-empty list of {path, source}")
    if len(files) > MAX_SENT_FILES:
        raise ValueError(f"at most {MAX_SENT_FILES} files per call")
    out: list[tuple[str, str | None]] = []
    total = 0
    for f in files:
        if not isinstance(f, dict) or not isinstance(f.get("path"), str):
            raise ValueError("each file needs a path and a source")
        rel = PurePosixPath(f["path"].replace("\\", "/").lstrip("/")).as_posix()
        if ".." in PurePosixPath(rel).parts or not rel.endswith(".py"):
            raise ValueError(f"bad path {f['path']!r}: relative .py paths only")
        src = f.get("source")
        total += len(src) if isinstance(src, str) else 0
        out.append((rel, src if isinstance(src, str) else None))
    if total > MAX_SENT_BYTES:
        raise ValueError("files too large for one call: send fewer per call")
    return name, out


def write_memo(
    store: LongTermStore,
    embedder: Embedder,
    path: str | os.PathLike,
    qualname: str,
    memo: str,
    *,
    language: str | None = None,
    repo: str | None = None,
) -> Node:
    """Set the memo of a code node; create the node if it does not exist (any language)."""
    target = Path(path).expanduser().resolve()
    root = find_root(target)
    repo = repo or root.name
    try:
        rel = _rel(root, target)
    except ValueError:
        rel = target.as_posix()
    nid = code_id(repo, rel, qualname.strip())
    memo = " ".join(memo.split())
    cur = store.get_node(nid)
    if cur is None:
        type_ = "function" if qualname.strip() else "file"
        lang = language or (target.suffix.lstrip(".") or "unknown")
        attrs: dict[str, Any] = {
            "type": type_,
            "repo": repo,
            "path": rel,
            "qualname": qualname.strip(),
            "language": lang,
            "memo": memo,
            "memo_stale": False,
        }
        label = qualname.strip() or rel
        text = compose_text(type_, rel, "", "", memo)
        node = Node(nid, NodeKind.ENTITY, label, text, "en", attrs)
        stored = store.add_node(node, embedder.embed([node.embed_text()])[0])
        if qualname.strip():
            file_id = code_id(repo, rel)
            if store.get_node(file_id) is not None:
                _ensure_edge(store, nid, "defined in", file_id, 1.0)
        return stored
    attrs = {**cur.attrs, "memo": memo, "memo_stale": False}
    text = compose_text(
        str(attrs.get("type", "function")),
        str(attrs.get("path", rel)),
        str(attrs.get("signature", "")),
        str(attrs.get("doc", "")),
        memo,
    )
    probe = Node(cur.id, cur.kind, cur.label, text)
    return store.update_node(
        nid, text=text, attrs=attrs, vector=embedder.embed([probe.embed_text()])[0]
    )
