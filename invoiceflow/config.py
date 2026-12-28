"""Configuration: read config.toml and resolve all paths."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

__version__ = "0.9.1"

DEFAULT_CONFIG_NAME = "config.toml"


class ConfigError(Exception):
    """The config file is missing or contains invalid values."""


@dataclass(frozen=True)
class Config:
    base_folder: Path
    invoice_in: Path
    invoice_out: Path
    workbook: Path
    backup_folder: Path
    log_folder: Path
    keep_backups: int
    keep_logs: int
    endpoint: str
    model: str
    num_ctx: int
    timeout_seconds: float
    keep_alive: str
    render_dpi: int
    max_page_images: int
    max_text_chars: int
    amount_tolerance: str
    require_net_and_vat: bool
    max_invoice_age_years: int


def _path(base: Path, value: str) -> Path:
    """Return value as a path; relative values are taken relative to base."""
    p = Path(value)
    # A Windows absolute path such as D:\x must stay absolute on Windows. On Linux
    # (tests) such a value is never used, because tests give POSIX paths.
    if p.is_absolute() or PureWindowsPath(value).is_absolute():
        return p
    return base / p


def _get(section: dict, key: str, kind: type, default):
    value = section.get(key, default)
    if kind is float and isinstance(value, int) and not isinstance(value, bool):
        value = float(value)
    if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
        raise ConfigError(f"'{key}' must be of type {kind.__name__}, got {value!r}")
    return value


def load_config(path: Path) -> Config:
    if not path.is_file():
        raise ConfigError(f"Config file not found: {path}")
    try:
        with path.open("rb") as fh:
            data = tomllib.load(fh)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"Config file {path} is not valid TOML: {exc}") from exc

    paths = data.get("paths", {})
    retention = data.get("retention", {})
    ollama = data.get("ollama", {})
    checks = data.get("checks", {})

    base = Path(_get(paths, "base_folder", str, r"D:\AI_local\readInvoice"))
    cfg = Config(
        base_folder=base,
        invoice_in=_path(base, _get(paths, "invoice_in", str, "invoiceIN")),
        invoice_out=_path(base, _get(paths, "invoice_out", str, "invoiceOUT")),
        workbook=_path(base, _get(paths, "workbook", str, "invoiceList.xlsx")),
        backup_folder=_path(base, _get(paths, "backup_folder", str, "backup")),
        log_folder=_path(base, _get(paths, "log_folder", str, "logs")),
        keep_backups=_get(retention, "keep_backups", int, 30),
        keep_logs=_get(retention, "keep_logs", int, 30),
        endpoint=_get(ollama, "endpoint", str, "http://localhost:11434"),
        model=_get(ollama, "model", str, "gemma4:12b"),
        num_ctx=_get(ollama, "num_ctx", int, 16384),
        timeout_seconds=_get(ollama, "timeout_seconds", float, 300.0),
        keep_alive=_get(ollama, "keep_alive", str, "10m"),
        render_dpi=_get(ollama, "render_dpi", int, 200),
        max_page_images=_get(ollama, "max_page_images", int, 3),
        max_text_chars=_get(ollama, "max_text_chars", int, 20000),
        amount_tolerance=_get(checks, "amount_tolerance", str, "0.02"),
        require_net_and_vat=_get(checks, "require_net_and_vat", bool, False),
        max_invoice_age_years=_get(checks, "max_invoice_age_years", int, 10),
    )
    for name in ("keep_backups", "keep_logs", "num_ctx", "render_dpi", "max_page_images"):
        if getattr(cfg, name) < 1:
            raise ConfigError(f"'{name}' must be at least 1")
    return cfg
