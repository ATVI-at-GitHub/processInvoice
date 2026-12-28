"""Shared test fixtures. All data is synthetic; nothing here is a real invoice."""

from __future__ import annotations

import logging
import shutil
from datetime import datetime
from pathlib import Path

import openpyxl
import pytest

from invoiceflow.config import load_config
from invoiceflow.extract import ExtractionError, ExtractionResult
from invoiceflow.models import ExtractedInvoice
from invoiceflow.processor import Run

__version__ = "0.1.0"

REPO = Path(__file__).resolve().parent.parent
TEMPLATE = REPO / "invoiceList.xlsx"
NOW = datetime(2026, 12, 28, 10, 0, 0)


def raw(**kw) -> ExtractedInvoice:
    """A valid synthetic invoice; override fields with keyword arguments."""
    base = dict(
        supplier="Muster GmbH", invoice_number="RE-0001", invoice_date="15.12.2026",
        item="Büromaterial", currency="EUR", gross_total="1.190,00", net_total="1.000,00",
        vat_total="190,00", is_credit_note=False,
    )
    base.update(kw)
    return ExtractedInvoice(**base)


class FakeExtractor:
    """Returns preset results by file name, instead of reading the file."""

    def __init__(self):
        self.results: dict[str, ExtractedInvoice | Exception] = {}

    def extract(self, path: Path) -> ExtractionResult:
        value = self.results.get(path.name)
        if value is None:
            raise ExtractionError("fake: unreadable")
        if isinstance(value, Exception):
            raise value
        return ExtractionResult(value, "ai")


class Env:
    def __init__(self, base: Path):
        self.base = base
        self.inp = base / "invoiceIN"
        self.out = base / "invoiceOUT"
        self.workbook = base / "invoiceList.xlsx"
        self.inp.mkdir()
        self.out.mkdir()
        shutil.copy(TEMPLATE, self.workbook)
        self.config_file = base / "config.toml"
        self.config_file.write_text(f"[paths]\nbase_folder = '{base}'\n", encoding="utf-8")
        self.cfg = load_config(self.config_file)
        self.extractor = FakeExtractor()
        self.log = logging.getLogger("invoiceflow.test")
        self.log.setLevel(logging.DEBUG)

    def add_invoice(self, name: str, data: ExtractedInvoice | Exception | None, content: bytes | None = None) -> Path:
        p = self.inp / name
        p.write_bytes(content if content is not None else f"synthetic invoice {name}".encode())
        if data is not None:
            self.extractor.results[name] = data
        return p

    def set_supplier(self, name: str, payment=None, booking=None) -> None:
        wb = openpyxl.load_workbook(self.workbook)
        for sheet, value in (("paymentMethods", payment), ("bookingCodes", booking)):
            ws = wb[sheet]
            for r in range(2, ws.max_row + 2):
                if ws.cell(r, 1).value in (None, name):
                    ws.cell(r, 1, name).data_type = "s"  # typed in Excel = text
                    if value is not None:
                        ws.cell(r, 2, value)
                    break
        wb.save(self.workbook)

    def run(self, dry_run: bool = False):
        return Run(self.cfg, self.extractor, self.log, dry_run=dry_run, now=NOW).execute()

    def sheet(self, name: str) -> list[list]:
        wb = openpyxl.load_workbook(self.workbook)
        ws = wb[name]
        return [[c.value for c in row] for row in ws.iter_rows(min_row=2) if any(c.value is not None for c in row)]

    def cells(self, name: str):
        return openpyxl.load_workbook(self.workbook)[name]


@pytest.fixture
def env(tmp_path: Path) -> Env:
    return Env(tmp_path)
