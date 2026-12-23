"""Environment check: is everything Archive needs installed?

    python main.py          (BL4z3es/installer runs this after requirements.txt)

Imports every dependency, one by one. A missing one stops with
`ModuleNotFoundError: No module named '<name>'`, which the installer reads and
installs. Loads no model and makes no network call. Exit 0 = ready.
"""

from __future__ import annotations

import importlib
import sys

# (module, what needs it); module names install under the same pip name, except PIP_NAME
PIP_NAME = {"PIL": "pillow"}
MODULES = [
    ("numpy", "core"),
    ("onnxruntime", "embed: EmbeddingGemma"),
    ("tokenizers", "embed: EmbeddingGemma"),
    ("huggingface_hub", "embed: model download"),
    ("model2vec", "embed: model2vec"),
    ("pypdf", "files: PDF"),
    ("PIL", "files: images"),
    ("tinytag", "files: music tags"),
    ("pytest", "dev: tests"),
    ("ruff", "dev: lint"),
]
ARCHIVE_MODULES = ["archive.core", "archive.service.daemon", "archive.service.mcp_http",
                   "archive.code", "archive.vb5"]  # fmt: skip


def version(mod) -> str:
    return str(getattr(mod, "__version__", "") or "installed")


def main() -> int:
    if sys.version_info < (3, 11):  # noqa: UP036 (the installer may run an older Python)
        print(f"Archive needs Python 3.11 or newer, this is {sys.version.split()[0]}")
        return 1
    for name, why in MODULES:
        try:
            mod = importlib.import_module(name)  # missing -> ModuleNotFoundError (installer fixes)
        except ModuleNotFoundError as exc:
            if exc.name == name and name in PIP_NAME:  # name the package pip knows
                raise ModuleNotFoundError(f"No module named '{PIP_NAME[name]}'") from None
            raise
        print(f"ok  {name:16} {version(mod):12} {why}")
    for name in ARCHIVE_MODULES:
        importlib.import_module(name)
    print(f"ok  archive          python {sys.version.split()[0]}")
    print("Archive environment is ready.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
