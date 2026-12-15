"""Environment check: is everything Archive needs installed?

    python main.py          (BL4z3es/installer runs this after requirements.txt)

Imports every dependency, one by one. A missing one stops with
`ModuleNotFoundError: No module named '<name>'`, which the installer reads and
installs. Loads no model and makes no network call. Exit 0 = ready.
"""

from __future__ import annotations

import importlib
import shutil
import sys

# (module, what needs it); module names install under the same pip name
MODULES = [
    ("numpy", "core"),
    ("onnxruntime", "embed: EmbeddingGemma"),
    ("tokenizers", "embed: EmbeddingGemma"),
    ("huggingface_hub", "embed: model download"),
    ("model2vec", "embed: model2vec"),
    ("mcp", "mcp: `archive mcp`"),
    ("anyio", "mcp: `archive mcp`"),
    ("pytest", "dev: tests"),
    ("ruff", "dev: lint"),
]
ARCHIVE_MODULES = ["archive.core", "archive.service.daemon", "archive.service.mcp_server",
                   "archive.service.hooks", "archive.code"]  # fmt: skip


def version(mod) -> str:
    return str(getattr(mod, "__version__", "") or "installed")


def main() -> int:
    if sys.version_info < (3, 11):  # noqa: UP036 (the installer may run an older Python)
        print(f"Archive needs Python 3.11 or newer, this is {sys.version.split()[0]}")
        return 1
    for name, why in MODULES:
        mod = importlib.import_module(name)  # missing -> ModuleNotFoundError (installer fixes it)
        print(f"ok  {name:16} {version(mod):12} {why}")
    for name in ARCHIVE_MODULES:
        importlib.import_module(name)
    print(f"ok  archive          python {sys.version.split()[0]}")
    if shutil.which("archive") is None:
        print("note: the `archive` command is not on PATH. Add this environment's scripts folder")
        print(
            "      (env\\Scripts on Windows, env/bin elsewhere) to PATH for the Claude Code plugin."
        )
    print("Archive environment is ready.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
