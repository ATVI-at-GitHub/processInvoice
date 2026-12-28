"""The invoice workflow: one run over all files in invoiceIN."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from .config import Config
from .extract import ExtractionError, Extractor, ModelUnavailable
from .files import MoveError, OutFolder, list_invoices, matches_stored_name
from .models import Invoice, InvoiceCheckError, check_invoice
from .suppliers import SupplierStatus, normalize_name
from .workbook import (BOOKING, PAYMENT, InvoiceWorkbook, OverviewRow, WorkbookError,
                       backup_workbook, check_writable, excel_lock_file)

__version__ = "0.10.0"


MODEL_DOWN_MESSAGE = "Ollama or the graphics card is not working properly"
MAX_MODEL_FAILURES_IN_ROW = 2


class RunAborted(Exception):
    """The run cannot start or must stop (folders missing, workbook locked, save failed)."""


@dataclass
class RunSummary:
    processed: list[str] = field(default_factory=list)
    waiting: list[str] = field(default_factory=list)
    duplicates: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    not_handled: list[str] = field(default_factory=list)
    aborted: str | None = None
    model_down: str | None = None  # the AI model could not be loaded; e-invoices were still booked


def _same_number(a: str, b: str) -> bool:
    return a.strip().casefold() == b.strip().casefold()


def generated_number_pattern(supplier: str, invoice_date: date) -> re.Pattern[str]:
    return re.compile(re.escape(f"{supplier}-{invoice_date:%Y-%m-%d}-") + r"(\d+)", re.IGNORECASE)


def next_generated_number(supplier: str, invoice_date: date, rows: list[OverviewRow]) -> str:
    pattern = generated_number_pattern(supplier, invoice_date)
    highest = 0
    for r in rows:
        if normalize_name(r.supplier) == normalize_name(supplier) and (m := pattern.fullmatch(r.invoice_number)):
            highest = max(highest, int(m[1]))
    return f"{supplier}-{invoice_date:%Y-%m-%d}-{highest + 1}"


def find_interrupted_row(inv: Invoice, supplier: str, file_name: str,
                         rows: list[OverviewRow], out: OutFolder) -> OverviewRow | None:
    """Find a row saved by an interrupted run whose file never reached invoiceOUT."""
    for r in rows:
        if not r.file_name or out.exists(r.file_name):
            continue
        if normalize_name(r.supplier) != normalize_name(supplier):
            continue
        if not matches_stored_name(file_name, r.file_name):
            continue
        if r.amount is None or r.amount != inv.gross:
            continue
        if inv.invoice_number:
            if _same_number(r.invoice_number, inv.invoice_number):
                return r
        elif r.invoice_date == inv.invoice_date and generated_number_pattern(supplier, inv.invoice_date).fullmatch(r.invoice_number):
            return r
    return None


class Run:
    def __init__(self, cfg: Config, extractor: Extractor, log: logging.Logger, *,
                 dry_run: bool = False, now: datetime | None = None):
        self.cfg = cfg
        self.extractor = extractor
        self.log = log
        self.dry_run = dry_run
        self.now = now or datetime.now()
        self.today = self.now.date()
        self.summary = RunSummary()
        self._backup_done = False
        self._model_failures_in_row = 0

    # ---- setup -----------------------------------------------------------------------

    def _open(self) -> tuple[InvoiceWorkbook, OutFolder]:
        for label, folder in (("Input folder", self.cfg.invoice_in), ("Output folder", self.cfg.invoice_out)):
            if not folder.is_dir():
                raise RunAborted(f"{label} not found: {folder}")
        if not self.cfg.workbook.is_file():
            raise RunAborted(f"Workbook not found: {self.cfg.workbook}")
        if not self.dry_run:
            try:
                check_writable(self.cfg.workbook)
            except WorkbookError as exc:
                raise RunAborted(str(exc)) from exc
        lock = excel_lock_file(self.cfg.workbook)
        if lock:
            self.log.warning("Excel lock file %s exists. If Excel is not open, it is left over and can be deleted.", lock.name)
        try:
            wb = InvoiceWorkbook(self.cfg.workbook)
        except WorkbookError as exc:
            raise RunAborted(str(exc)) from exc
        return wb, OutFolder(self.cfg.invoice_out)

    def _persist(self, wb: InvoiceWorkbook) -> None:
        """Back up once per run (before the first change), then save the workbook."""
        if self.dry_run:
            return
        try:
            if not self._backup_done:
                target = backup_workbook(self.cfg.workbook, self.cfg.backup_folder, self.cfg.keep_backups, self.now)
                self._backup_done = True
                self.log.info("Workbook backed up to %s", target.name)
            wb.save()
        except (WorkbookError, OSError) as exc:
            raise RunAborted(f"Saving the workbook failed: {exc}") from exc

    # ---- run -----------------------------------------------------------------------------

    def execute(self) -> RunSummary:
        prefix = "DRY RUN – nothing will be changed. " if self.dry_run else ""
        self.log.info("%sInput folder: %s", prefix, self.cfg.invoice_in)
        try:
            wb, out = self._open()
        except RunAborted as exc:
            self.summary.aborted = str(exc)
            self.log.error("Run stopped: %s", exc)
            return self.summary

        files = list_invoices(self.cfg.invoice_in)
        if not files:
            self.log.info("No invoices in %s.", self.cfg.invoice_in.name)

        # Load the model before anything is changed, if any file will need it.
        needs_ai = getattr(self.extractor, "needs_ai", None)
        if needs_ai is not None and any(needs_ai(p) for p in files):
            self.log.info("Loading the AI model %s (the first time can take a while) ...", self.cfg.model)
            try:
                self.extractor.warm_up()
            except ModelUnavailable as exc:
                # Invoices that need the model stay in invoiceIN untouched. E-invoices are still
                # booked, with their original item text and a warning.
                self.extractor.model_available = False
                self.summary.model_down = f"{MODEL_DOWN_MESSAGE}: {exc}"
                self.log.error("%s. Invoices that need the AI model stay in %s; e-invoices are booked "
                               "without English item text.", self.summary.model_down, self.cfg.invoice_in.name)

        for i, path in enumerate(files):
            try:
                self._process(path, wb, out)
                if self._model_failures_in_row >= MAX_MODEL_FAILURES_IN_ROW:
                    raise RunAborted(f"{MODEL_DOWN_MESSAGE}: {MAX_MODEL_FAILURES_IN_ROW} invoices in a row could not be read by the AI model")
            except RunAborted as exc:
                if path.name in self.summary.failed:  # this invoice was already counted
                    self.summary.failed.remove(path.name)
                self.summary.aborted = str(exc)
                self.summary.not_handled = [p.name for p in files[i + 1:]]
                self.summary.failed.append(path.name)
                self.log.error("Run stopped at %s: %s", path.name, exc)
                break
            except _MoveFailed as exc:
                self.summary.failed.append(path.name)
                self.log.error("%s", exc)
            except Exception as exc:  # one failing invoice must not stop the others
                self.summary.failed.append(path.name)
                self.log.error("%s: unexpected error (%s)", path.name, type(exc).__name__)
                self.log.debug("Details for %s", path.name, exc_info=True)
        self._log_summary()
        return self.summary

    def _fail(self, path: Path, reason: str) -> None:
        self.summary.failed.append(path.name)
        self.log.warning("%s: not processed, left in %s – %s", path.name, self.cfg.invoice_in.name, reason)

    def _process(self, path: Path, wb: InvoiceWorkbook, out: OutFolder) -> None:
        if self.summary.model_down and self.extractor.ai_need(path) == "full":
            self.summary.not_handled.append(path.name)
            self.log.warning("%s: not processed, left in %s – the AI model is not available.",
                             path.name, self.cfg.invoice_in.name)
            return
        try:
            result = self.extractor.extract(path)
        except ModelUnavailable as exc:
            self._model_failures_in_row += 1
            self._fail(path, str(exc))
            return
        except ExtractionError as exc:
            self._model_failures_in_row = 0
            self._fail(path, str(exc))
            return
        self._model_failures_in_row = 0
        try:
            inv = check_invoice(
                result.raw,
                today=self.today,
                tolerance=Decimal(self.cfg.amount_tolerance),
                require_net_and_vat=self.cfg.require_net_and_vat,
                max_age_years=self.cfg.max_invoice_age_years,
            )
        except InvoiceCheckError as exc:
            who = f" (supplier: {exc.supplier})" if exc.supplier else ""
            self._fail(path, f"{'; '.join(exc.problems)}{who}")
            return

        for warning in getattr(result, "warnings", []):
            self.log.warning("%s: %s.", path.name, warning)
        for warning in inv.warnings:
            self.log.warning("%s: %s. Please check.", path.name, warning)
        if inv.net is None or inv.vat is None:
            self.log.warning("%s: net or VAT not readable, check net + VAT = gross was not possible.", path.name)

        status = wb.supplier_directory().lookup(inv.supplier)
        rows = wb.overview_rows()

        # 1. Finish a move interrupted by an earlier run.
        row = find_interrupted_row(inv, status.name, path.name, rows, out)
        if row is not None:
            if self.dry_run:
                self.log.info("%s: row %d already booked, would finish the move as '%s'.", path.name, row.row, row.file_name)
            else:
                self._move(path, out, row.file_name, booked=True)
                self.log.warning("%s: finished an interrupted move (row %d, '%s').", path.name, row.row, row.file_name)
            self.summary.processed.append(path.name)
            return

        # 2. Duplicates.
        identical = out.find_identical(path)
        if identical is not None:
            self._duplicate(path, f"identical file already in {self.cfg.invoice_out.name}: '{identical.name}'")
            return
        if inv.invoice_number:
            for r in rows:
                if normalize_name(r.supplier) == normalize_name(status.name) and _same_number(r.invoice_number, inv.invoice_number):
                    self._duplicate(path, f"invoice {inv.invoice_number} of {status.name} already booked in row {r.row} ('{r.file_name}')")
                    return

        # 3. Supplier data.
        if not status.complete:
            self._wait_for_supplier(path, status, wb)
            return

        # 4. Book: decide the final name, save the row, then move the file.
        number = inv.invoice_number
        if not number:
            number = next_generated_number(status.name, inv.invoice_date, rows)
            self.log.warning("%s: no invoice number found, generated '%s'. Please check.", path.name, number)
        final_name = out.free_name(path.name, reserved={r.file_name.casefold() for r in rows if r.file_name})
        row_no = wb.add_overview_row(
            invoice_date=inv.invoice_date, item=inv.item, supplier=status.name, amount=inv.gross,
            currency=inv.currency, payment_method=status.payment_method, booking_code=status.booking_code,
            booking_code_format=wb.booking_code_format(status.booking_row), invoice_number=number,
            file_name=final_name,
        )
        self._persist(wb)
        details = f"{status.name} | {inv.invoice_date:%d.%m.%Y} | {inv.gross} {inv.currency} | no. {number}"
        if self.dry_run:
            self.log.info("%s: would be booked as row %d -> '%s' | %s | %s (read via %s)",
                          path.name, row_no, final_name, details, inv.item, result.source)
        else:
            self._move(path, out, final_name, booked=True)
            self.log.info("%s: booked in row %d, moved as '%s' | %s", path.name, row_no, final_name, details)
        if inv.gross < 0:
            self.log.warning("%s: negative amount %s %s %s in row %d (credit note?). Please check that this is correct.",
                             path.name, inv.gross, inv.currency, "would be booked" if self.dry_run else "booked", row_no)
        if final_name != path.name:
            self.log.warning("%s: name already used in %s, stored as '%s'.", path.name, self.cfg.invoice_out.name, final_name)
        self.summary.processed.append(path.name)

    def _move(self, path: Path, out: OutFolder, name: str, booked: bool) -> None:
        try:
            out.move_in(path, name)
        except MoveError as exc:
            hint = " The row is saved; the next run finishes the move." if booked else ""
            raise _MoveFailed(f"{path.name}: {exc}.{hint}") from exc

    def _duplicate(self, path: Path, reason: str) -> None:
        self.summary.duplicates.append(path.name)
        self.log.warning("%s: duplicate, left in %s – %s", path.name, self.cfg.invoice_in.name, reason)

    def _wait_for_supplier(self, path: Path, status: SupplierStatus, wb: InvoiceWorkbook) -> None:
        changed = False
        if not status.in_payment_sheet:
            wb.add_supplier(PAYMENT, status.name)
            changed = True
        if not status.in_booking_sheet:
            wb.add_supplier(BOOKING, status.name)
            changed = True
        similar = f" Similar known supplier: {', '.join(status.similar)}." if status.similar else ""
        if status.payment_method is None:
            self.log.warning("Payment Method missing for supplier '%s' (file %s). Please fill it in on sheet %s.%s",
                             status.name, path.name, PAYMENT, similar)
        if status.booking_code is None:
            self.log.warning("Booking Code missing for supplier '%s' (file %s). Please fill it in on sheet %s.%s",
                             status.name, path.name, BOOKING, similar)
        if changed:
            self._persist(wb)
            if not self.dry_run:
                self.log.info("Supplier '%s' added to the supplier sheets.", status.name)
        self.summary.waiting.append(path.name)

    def _log_summary(self) -> None:
        s = self.summary
        self.log.info("Summary: processed %d, waiting for supplier data %d, duplicates %d, failed %d.",
                      len(s.processed), len(s.waiting), len(s.duplicates), len(s.failed))
        if s.not_handled:
            reason = "the AI model was not available" if s.model_down and not s.aborted else "the run stopped"
            self.log.info("Not handled because %s: %s", reason, ", ".join(s.not_handled))


class _MoveFailed(Exception):
    pass
