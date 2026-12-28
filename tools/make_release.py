"""Refresh latest_release/ with exactly the files needed to run the tool on Windows.

Usage: python tools/make_release.py
The folder is emptied and filled again, so removed source files disappear from it too.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

__version__ = "0.9.1"

REPO = Path(__file__).resolve().parent.parent
RELEASE = REPO / "latest_release"
TOP_LEVEL_FILES = ["setup.cmd", "run_script.cmd", "uninstall.cmd", "process_invoices.py", "config.toml",
                   "requirements.txt", "requirements-pymupdf.txt", "README.md", "HISTORY.md"]
PACKAGE = "invoiceflow"


def release_files() -> list[Path]:
    """Source files (relative to the repository) that belong in the release folder."""
    files = [Path(name) for name in TOP_LEVEL_FILES]
    files += sorted(p.relative_to(REPO) for p in (REPO / PACKAGE).glob("*.py"))
    return files


def make_release() -> list[Path]:
    if RELEASE.exists():
        shutil.rmtree(RELEASE)
    copied = []
    for rel in release_files():
        target = RELEASE / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / rel, target)
        copied.append(rel)
    return copied


if __name__ == "__main__":
    for rel in make_release():
        print(f"copied {rel.as_posix()}")
    sys.exit(0)
