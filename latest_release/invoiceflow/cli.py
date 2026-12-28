"""Command line: process_invoices.py [--config FILE] [--check | --dry-run] [--version]"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime
from pathlib import Path

from .config import DEFAULT_CONFIG_NAME, Config, ConfigError, load_config
from .extract import Extractor, OllamaModel
from .processor import Run
from .workbook import InvoiceWorkbook, WorkbookError, check_writable, excel_lock_file

__version__ = "0.10.0"

LOGGER_NAME = "invoiceflow"
LOG_PREFIX = "run_"


def build_parser(default_config: Path) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="process_invoices.py",
        description="Read invoices from invoiceIN with a local AI model and add them to invoiceList.xlsx.",
    )
    p.add_argument("--config", type=Path, default=default_config,
                   help=f"config file (default: {DEFAULT_CONFIG_NAME} next to the script)")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true",
                      help="check folders, workbook, Ollama and model; changes nothing")
    mode.add_argument("--dry-run", action="store_true",
                      help="read and report all invoices; changes no file and no workbook")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def setup_logging(log_file: Path | None, keep_logs: int) -> logging.Logger:
    log = logging.getLogger(LOGGER_NAME)
    log.setLevel(logging.DEBUG)
    log.handlers.clear()
    log.propagate = False
    console = logging.StreamHandler(sys.stdout)
    console.setLevel(logging.INFO)
    console.setFormatter(logging.Formatter("%(levelname)-7s %(message)s"))
    log.addHandler(console)
    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        fh = logging.FileHandler(log_file, encoding="utf-8")
        fh.setLevel(logging.DEBUG)
        fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(message)s"))
        log.addHandler(fh)
        rotate_logs(log_file.parent, keep_logs)
    return log


def rotate_logs(folder: Path, keep: int) -> None:
    logs = sorted(p for p in folder.glob(f"{LOG_PREFIX}*.log") if p.is_file())
    for old in logs[: max(0, len(logs) - keep)]:
        try:
            old.unlink()
        except OSError:
            pass


def close_logging(log: logging.Logger) -> None:
    for h in list(log.handlers):
        h.close()
        log.removeHandler(h)
    log.propagate = True


def run_check(cfg: Config, log: logging.Logger, model: OllamaModel | None) -> bool:
    """Check the target system without changing anything."""
    ok = True

    def report(good: bool, text: str) -> None:
        nonlocal ok
        ok = ok and good
        log.info("%s %s", "[OK]   " if good else "[FAIL] ", text)

    report(cfg.base_folder.is_dir(), f"Base folder {cfg.base_folder}")
    report(cfg.invoice_in.is_dir(), f"Input folder {cfg.invoice_in}")
    report(cfg.invoice_out.is_dir(), f"Output folder {cfg.invoice_out}")
    if cfg.workbook.is_file():
        try:
            InvoiceWorkbook(cfg.workbook)
            report(True, f"Workbook {cfg.workbook.name}: sheets and headers as expected")
        except WorkbookError as exc:
            report(False, str(exc))
        try:
            check_writable(cfg.workbook)
            report(True, f"Workbook {cfg.workbook.name} is not locked")
        except WorkbookError as exc:
            report(False, str(exc))
        lock = excel_lock_file(cfg.workbook)
        if lock:
            log.warning("Excel lock file %s exists (Excel open, or left over).", lock.name)
    else:
        report(False, f"Workbook not found: {cfg.workbook}")
    if model is None:
        report(False, "Python package 'ollama' not installed")
    else:
        good, text = model.check()
        report(good, text)
    try:
        import pymupdf  # noqa: F401
        report(True, "PyMuPDF installed")
    except ImportError:
        report(False, "Python package 'pymupdf' not installed")
    log.info("Check %s.", "passed" if ok else "FAILED")
    return ok


def main(argv: list[str] | None = None, *, default_config: Path | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    default_config = default_config or Path(__file__).resolve().parent.parent / DEFAULT_CONFIG_NAME
    args = build_parser(default_config).parse_args(argv)

    try:
        cfg = load_config(args.config)
    except ConfigError as exc:
        print(f"ERROR   {exc}", file=sys.stderr)
        return 2

    now = datetime.now()
    # --check and --dry-run change no file, so they log to the screen only.
    log_file = None
    if not (args.check or args.dry_run) and cfg.log_folder.parent.is_dir():
        log_file = cfg.log_folder / f"{LOG_PREFIX}{now:%Y-%m-%d_%H-%M-%S}.log"
    log = setup_logging(log_file, cfg.keep_logs)
    log.info("process_invoices %s – model %s at %s", __version__, cfg.model, cfg.endpoint)

    try:
        try:
            model = OllamaModel(endpoint=cfg.endpoint, model=cfg.model, num_ctx=cfg.num_ctx,
                                timeout=cfg.timeout_seconds, keep_alive=cfg.keep_alive)
        except ImportError:
            model = None
        if args.check:
            return 0 if run_check(cfg, log, model) else 1
        if model is None:
            log.error("Python package 'ollama' is not installed. See README.md.")
            return 2
        extractor = Extractor(model, dpi=cfg.render_dpi, max_page_images=cfg.max_page_images,
                              max_text_chars=cfg.max_text_chars)
        summary = Run(cfg, extractor, log, dry_run=args.dry_run, now=now).execute()
        return 2 if (summary.aborted or summary.model_down) else 0
    finally:
        close_logging(log)
