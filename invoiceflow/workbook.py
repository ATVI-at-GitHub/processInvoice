"""Read and write invoiceList.xlsx safely."""

from __future__ import annotations

import os
import re
import shutil
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import openpyxl
from openpyxl.worksheet.worksheet import Worksheet

from .suppliers import SupplierDirectory, normalize_name

__version__ = "0.1.0"

OVERVIEW = "overviewInvoices"
PAYMENT = "paymentMethods"
BOOKING = "bookingCodes"

HEADERS = {
    OVERVIEW: ["File Name", "Date", "Supplier", "Item", "Invoice Number", "Amount",
               "Currency", "Payment Method", "Booking Code"],
    PAYMENT: ["Supplier", "Payment Method"],
    BOOKING: ["Supplier", "Booking Code"],
}
SHEET_ORDER = [OVERVIEW, PAYMENT, BOOKING]
# Column number (1-based) of each overview header; the order is defined only in HEADERS.
COL = {name: i for i, name in enumerate(HEADERS[OVERVIEW], start=1)}
N_COLS = len(HEADERS[OVERVIEW])

DATE_FORMAT = "DD.MM.YYYY"
AMOUNT_FORMAT = "#,##0.00\\ _€"
TEXT_FORMAT = "@"


def set_text(ws: Worksheet, row: int, col: int, value):
    """Write a value that comes from an invoice or a file name as plain text.

    openpyxl stores a string starting with '=' as a formula. Forcing the data type to
    's' makes Excel show it as text, so invoice content can never become a formula.
    """
    cell = ws.cell(row, col, value)
    if isinstance(value, str):
        cell.data_type = "s"
    return cell


class WorkbookError(Exception):
    """The workbook is missing, locked or has an unexpected structure."""


@dataclass(frozen=True)
class OverviewRow:
    row: int
    invoice_date: date | None
    supplier: str
    amount: Decimal | None
    invoice_number: str
    file_name: str


def check_writable(path: Path) -> None:
    """Raise WorkbookError if the workbook is missing or open in another program (Excel).

    On Windows, Excel keeps the file open with a sharing lock, so opening it for
    writing fails. The file content is not changed by this check.
    """
    if not path.is_file():
        raise WorkbookError(f"Workbook not found: {path}")
    try:
        with path.open("r+b"):
            pass
    except PermissionError as exc:
        raise WorkbookError(
            f"Workbook {path.name} cannot be written. Is it open in Excel? Close it and run again."
        ) from exc
    except OSError as exc:
        raise WorkbookError(f"Workbook {path.name} cannot be opened for writing: {exc}") from exc


def excel_lock_file(path: Path) -> Path | None:
    """Return Excel's owner file (~$...) next to the workbook, if present."""
    for name in ("~$" + path.name, "~$" + path.name[2:]):
        candidate = path.with_name(name)
        if candidate.exists():
            return candidate
    return None


def last_used_row(ws: Worksheet, columns: int) -> int:
    """Last row with a value in the first `columns` columns (formatted empty rows are ignored)."""
    for r in range(ws.max_row, 1, -1):
        if any(ws.cell(r, c).value not in (None, "") for c in range(1, columns + 1)):
            return r
    return 1


def _cell_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _cell_date(value) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return None


def _cell_amount(value) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, Decimal)):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(repr(value)).quantize(Decimal("0.01"))
    return None


class InvoiceWorkbook:
    def __init__(self, path: Path):
        self.path = path
        try:
            self.wb = openpyxl.load_workbook(path)
        except Exception as exc:
            raise WorkbookError(f"Workbook {path.name} cannot be read ({type(exc).__name__}: {exc})") from exc
        self.check_structure()
        self.overview = self.wb[OVERVIEW]
        self.payment = self.wb[PAYMENT]
        self.booking = self.wb[BOOKING]

    def check_structure(self) -> None:
        names = self.wb.sheetnames
        if names[: len(SHEET_ORDER)] != SHEET_ORDER:
            raise WorkbookError(f"Unexpected sheets {names}; expected {SHEET_ORDER} in this order")
        for sheet, headers in HEADERS.items():
            ws = self.wb[sheet]
            found = [ws.cell(1, c).value for c in range(1, len(headers) + 1)]
            found = [str(v).strip() if v is not None else None for v in found]
            if found != headers:
                raise WorkbookError(f"Sheet '{sheet}' has headers {found}; expected {headers}")

    # ---- supplier sheets -------------------------------------------------------------

    def _supplier_values(self, ws: Worksheet) -> dict[str, tuple[str, object, int]]:
        """normalized name -> (name as stored, value, row). The first row wins."""
        result: dict[str, tuple[str, object, int]] = {}
        for r in range(2, last_used_row(ws, 2) + 1):
            name = _cell_text(ws.cell(r, 1).value)
            if not name:
                continue
            key = normalize_name(name)
            if key not in result:
                result[key] = (name, ws.cell(r, 2).value, r)
        return result

    def supplier_directory(self) -> SupplierDirectory:
        return SupplierDirectory(self._supplier_values(self.payment), self._supplier_values(self.booking))

    def add_supplier(self, sheet: str, name: str) -> None:
        ws = self.wb[sheet]
        r = last_used_row(ws, 2) + 1
        set_text(ws, r, 1, name)

    def booking_code_format(self, row: int) -> str:
        return self.booking.cell(row, 2).number_format

    # ---- overview ----------------------------------------------------------------------

    def overview_rows(self) -> list[OverviewRow]:
        rows = []
        ws = self.overview
        for r in range(2, last_used_row(ws, N_COLS) + 1):
            values = {name: ws.cell(r, c).value for name, c in COL.items()}
            if all(v in (None, "") for v in values.values()):
                continue
            rows.append(OverviewRow(
                row=r,
                invoice_date=_cell_date(values["Date"]),
                supplier=_cell_text(values["Supplier"]),
                amount=_cell_amount(values["Amount"]),
                invoice_number=_cell_text(values["Invoice Number"]),
                file_name=_cell_text(values["File Name"]),
            ))
        return rows

    def add_overview_row(self, *, invoice_date: date, item: str, supplier: str, amount: Decimal,
                         currency: str, payment_method, booking_code, booking_code_format: str,
                         invoice_number: str, file_name: str) -> int:
        ws = self.overview
        r = last_used_row(ws, N_COLS) + 1
        set_text(ws, r, COL["File Name"], file_name)
        ws.cell(r, COL["Date"], invoice_date).number_format = DATE_FORMAT
        set_text(ws, r, COL["Supplier"], supplier)
        set_text(ws, r, COL["Item"], item)
        set_text(ws, r, COL["Invoice Number"], invoice_number).number_format = TEXT_FORMAT
        ws.cell(r, COL["Amount"], amount).number_format = AMOUNT_FORMAT
        set_text(ws, r, COL["Currency"], currency)
        ws.cell(r, COL["Payment Method"], payment_method)
        ws.cell(r, COL["Booking Code"], booking_code).number_format = booking_code_format
        return r

    # ---- saving --------------------------------------------------------------------------

    def save(self) -> None:
        """Save to a temporary file in the same folder, check it, then replace the original."""
        tmp = self.path.with_name(f".{self.path.stem}.saving{self.path.suffix}")
        try:
            self.wb.save(tmp)
            openpyxl.load_workbook(tmp, read_only=True).close()
            os.replace(tmp, self.path)
        except PermissionError as exc:
            raise WorkbookError(
                f"Workbook {self.path.name} could not be saved. Is it open in Excel?"
            ) from exc
        except OSError as exc:
            raise WorkbookError(f"Workbook {self.path.name} could not be saved: {exc}") from exc
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass


BACKUP_PATTERN = re.compile(r"^(?P<stem>.+)_\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}(?:_\d+)?\.xlsx$")


def backup_workbook(path: Path, backup_folder: Path, keep: int, now: datetime) -> Path:
    """Copy the workbook to backup_folder and delete the oldest backups beyond `keep`."""
    backup_folder.mkdir(parents=True, exist_ok=True)
    stamp = now.strftime("%Y-%m-%d_%H-%M-%S")
    target = backup_folder / f"{path.stem}_{stamp}{path.suffix}"
    n = 1
    while target.exists():
        target = backup_folder / f"{path.stem}_{stamp}_{n}{path.suffix}"
        n += 1
    shutil.copy2(path, target)
    backups = sorted(
        p for p in backup_folder.iterdir()
        if p.is_file() and (m := BACKUP_PATTERN.match(p.name)) and m["stem"] == path.stem
    )
    for old in backups[: max(0, len(backups) - keep)]:
        old.unlink()
    return target
