"""File handling: list invoices, hash, choose a free name in invoiceOUT, move safely."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
from pathlib import Path

__version__ = "0.1.0"

PART_SUFFIX = ".part"
IGNORED_NAMES = {"desktop.ini", "thumbs.db", ".ds_store"}


class MoveError(Exception):
    """The file could not be moved safely."""


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def is_ignored(path: Path) -> bool:
    name = path.name
    return (
        name.lower() in IGNORED_NAMES
        or name.startswith("~$")
        or name.startswith(".")
        or name.endswith(PART_SUFFIX)
    )


def list_invoices(folder: Path) -> list[Path]:
    return sorted(
        (p for p in folder.iterdir() if p.is_file() and not is_ignored(p)),
        key=lambda p: p.name.casefold(),
    )


def matches_stored_name(original: str, stored: str) -> bool:
    """True if `stored` is `original` or `original` plus a numeric suffix (name_1.pdf)."""
    if stored.casefold() == original.casefold():
        return True
    stem, ext = os.path.splitext(original)
    return re.fullmatch(re.escape(stem) + r"_\d+" + re.escape(ext), stored, re.IGNORECASE) is not None


class OutFolder:
    """invoiceOUT with case-insensitive name lookup (as on Windows) and lazy hashing."""

    def __init__(self, folder: Path):
        self.folder = folder
        self._names: dict[str, str] = {}
        self._by_size: dict[int, list[Path]] = {}
        self._hashes: dict[Path, str] = {}
        for p in folder.iterdir():
            if p.is_file() and not p.name.endswith(PART_SUFFIX):
                self._add(p)

    def _add(self, p: Path) -> None:
        self._names[p.name.casefold()] = p.name
        self._by_size.setdefault(p.stat().st_size, []).append(p)

    def exists(self, name: str) -> bool:
        return name.casefold() in self._names

    def find_identical(self, path: Path) -> Path | None:
        """Return a file in invoiceOUT with the same content (SHA-256), if any."""
        candidates = self._by_size.get(path.stat().st_size, [])
        if not candidates:
            return None
        digest = sha256(path)
        for c in candidates:
            if c not in self._hashes:
                self._hashes[c] = sha256(c)
            if self._hashes[c] == digest:
                return c
        return None

    def free_name(self, name: str, reserved: set[str]) -> str:
        """`name`, or `stem_1.ext`, `stem_2.ext`, ... if taken in invoiceOUT or reserved
        (reserved = file names already used in the workbook, compared case-insensitively)."""
        stem, ext = os.path.splitext(name)
        candidate, n = name, 1
        while self.exists(candidate) or candidate.casefold() in reserved:
            candidate = f"{stem}_{n}{ext}"
            n += 1
        return candidate

    def move_in(self, src: Path, name: str) -> Path:
        """Copy src to invoiceOUT/name, verify the copy, then delete src. Never overwrites."""
        if self.exists(name):
            raise MoveError(f"'{name}' already exists in {self.folder.name}")
        target = self.folder / name
        part = self.folder / (name + PART_SUFFIX)
        try:
            shutil.copy2(src, part)
            if sha256(part) != sha256(src):
                raise MoveError("copy differs from the original")
            if target.exists():
                raise MoveError(f"'{name}' appeared in {self.folder.name} during the move")
            os.replace(part, target)
        except (OSError, MoveError) as exc:
            if part.exists():
                try:
                    part.unlink()
                except OSError:
                    pass
            if isinstance(exc, MoveError):
                raise
            raise MoveError(f"copy to {self.folder.name} failed: {exc}") from exc
        self._add(target)
        try:
            src.unlink()
        except OSError as exc:
            raise MoveError(
                f"copied to {self.folder.name} as '{name}', but could not be removed from the input folder: {exc}"
            ) from exc
        return target
