"""Workflow tests with a fake extractor (no AI, no real invoices)."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

import pytest

from invoiceflow import files as files_module
from invoiceflow.files import MoveError

from .conftest import raw

__version__ = "0.9.1"


def known(env, name="Muster GmbH"):
    env.set_supplier(name, payment="Überweisung", booking="4400")


def test_known_supplier_is_booked_and_moved(env):
    known(env)
    env.add_invoice("a.pdf", raw())
    s = env.run()
    assert s.processed == ["a.pdf"]
    assert not (env.inp / "a.pdf").exists()
    assert (env.out / "a.pdf").exists()
    rows = env.sheet("overviewInvoices")
    assert len(rows) == 1
    fname, d, sup, item, number, amount, cur, pm, bc = rows[0]
    assert d == datetime(2026, 12, 15)
    assert (item, sup, cur, pm, bc, number, fname) == ("Büromaterial", "Muster GmbH", "EUR", "Überweisung", "4400", "RE-0001", "a.pdf")
    assert Decimal(str(amount)) == Decimal("1190.00")


def test_cell_formats_of_new_row(env):
    known(env)
    env.add_invoice("a.pdf", raw(invoice_number="000123"))
    env.run()
    ws = env.cells("overviewInvoices")
    assert ws["B2"].number_format == "DD.MM.YYYY"
    assert ws["F2"].number_format == "#,##0.00\\ _€"
    assert ws["E2"].number_format == "@"
    assert ws["E2"].value == "000123"
    assert isinstance(ws["F2"].value, (int, float))


def test_booking_code_written_exactly_as_entered(env):
    env.set_supplier("Muster GmbH", payment="Lastschrift", booking=4400)
    env.add_invoice("a.pdf", raw())
    env.run()
    assert env.cells("overviewInvoices")["I2"].value == 4400


def test_new_supplier_added_and_invoice_waits(env, caplog):
    env.add_invoice("a.pdf", raw(supplier="Neu AG"))
    s = env.run()
    assert s.waiting == ["a.pdf"]
    assert (env.inp / "a.pdf").exists()
    assert env.sheet("overviewInvoices") == []
    assert env.sheet("paymentMethods") == [["Neu AG", None]]
    assert env.sheet("bookingCodes") == [["Neu AG", None]]
    text = caplog.text
    assert "Payment Method missing for supplier 'Neu AG' (file a.pdf)" in text
    assert "Booking Code missing for supplier 'Neu AG' (file a.pdf)" in text


def test_supplier_listed_with_empty_value_warns_again_without_new_row(env, caplog):
    env.set_supplier("Neu AG")
    env.add_invoice("a.pdf", raw(supplier="neu  ag"))
    s = env.run()
    assert s.waiting == ["a.pdf"]
    assert env.sheet("paymentMethods") == [["Neu AG", None]]
    assert env.sheet("bookingCodes") == [["Neu AG", None]]
    assert "Payment Method missing for supplier 'Neu AG'" in caplog.text


def test_only_one_value_known(env, caplog):
    env.set_supplier("Neu AG", payment="Kreditkarte")
    wb_rows_before = env.sheet("bookingCodes")
    env.add_invoice("a.pdf", raw(supplier="Neu AG"))
    s = env.run()
    assert s.waiting == ["a.pdf"]
    assert "Payment Method missing" not in caplog.text
    assert "Booking Code missing for supplier 'Neu AG'" in caplog.text
    assert env.sheet("paymentMethods") == [["Neu AG", "Kreditkarte"]]
    assert env.sheet("bookingCodes") == wb_rows_before


def test_two_invoices_from_same_new_supplier_create_one_row_per_sheet(env):
    env.add_invoice("a.pdf", raw(supplier="Neu AG", invoice_number="1"))
    env.add_invoice("b.pdf", raw(supplier="Neu AG", invoice_number="2"))
    s = env.run()
    assert s.waiting == ["a.pdf", "b.pdf"]
    assert env.sheet("paymentMethods") == [["Neu AG", None]]
    assert env.sheet("bookingCodes") == [["Neu AG", None]]


def test_second_run_after_values_filled_in(env):
    env.add_invoice("a.pdf", raw(supplier="Neu AG"))
    env.run()
    env.set_supplier("Neu AG", payment="Überweisung", booking="4980")
    s = env.run()
    assert s.processed == ["a.pdf"]
    assert len(env.sheet("overviewInvoices")) == 1
    assert (env.out / "a.pdf").exists()


def test_similar_supplier_is_not_matched(env, caplog):
    known(env, "Muster GmbH")
    env.add_invoice("a.pdf", raw(supplier="Muster GmbH & Co. KG"))
    s = env.run()
    assert s.waiting == ["a.pdf"]
    assert "Similar known supplier: Muster GmbH" in caplog.text
    assert ["Muster GmbH & Co. KG", None] in env.sheet("paymentMethods")


def test_duplicate_by_supplier_and_number(env, caplog):
    known(env)
    env.add_invoice("a.pdf", raw())
    env.run()
    env.add_invoice("b.pdf", raw())
    s = env.run()
    assert s.duplicates == ["b.pdf"]
    assert (env.inp / "b.pdf").exists()
    assert len(env.sheet("overviewInvoices")) == 1
    assert "duplicate" in caplog.text


def test_duplicate_by_identical_file(env):
    known(env)
    env.add_invoice("a.pdf", raw(), content=b"same bytes")
    env.run()
    env.add_invoice("copy.pdf", raw(invoice_number="OTHER"), content=b"same bytes")
    s = env.run()
    assert s.duplicates == ["copy.pdf"]
    assert len(env.sheet("overviewInvoices")) == 1


def test_invoice_without_number_gets_generated_number(env, caplog):
    known(env)
    env.add_invoice("a.pdf", raw(invoice_number=None))
    env.add_invoice("b.pdf", raw(invoice_number=None, gross_total="119,00", net_total="100,00", vat_total="19,00"))
    s = env.run()
    assert s.processed == ["a.pdf", "b.pdf"]
    numbers = [r[4] for r in env.sheet("overviewInvoices")]
    assert numbers == ["Muster GmbH-2026-12-15-1", "Muster GmbH-2026-12-15-2"]
    assert "no invoice number found, generated 'Muster GmbH-2026-12-15-1'" in caplog.text


def test_generated_counter_continues_in_later_run(env):
    known(env)
    env.add_invoice("a.pdf", raw(invoice_number=None))
    env.run()
    env.add_invoice("b.pdf", raw(invoice_number=None, gross_total="119,00", net_total="100,00", vat_total="19,00"))
    env.run()
    assert [r[4] for r in env.sheet("overviewInvoices")] == ["Muster GmbH-2026-12-15-1", "Muster GmbH-2026-12-15-2"]


def test_file_name_already_in_invoice_out(env, caplog):
    known(env)
    (env.out / "a.pdf").write_bytes(b"older, different file")
    (env.out / "a_1.pdf").write_bytes(b"another older file")
    env.add_invoice("A.pdf", raw())
    s = env.run()
    assert s.processed == ["A.pdf"]
    assert (env.out / "A_2.pdf").exists()
    assert (env.out / "a.pdf").read_bytes() == b"older, different file"
    assert env.sheet("overviewInvoices")[0][0] == "A_2.pdf"


def test_unreadable_invoice_stays_and_others_continue(env, caplog):
    known(env)
    env.add_invoice("bad.pdf", None)
    env.add_invoice("good.pdf", raw())
    s = env.run()
    assert s.failed == ["bad.pdf"]
    assert s.processed == ["good.pdf"]
    assert (env.inp / "bad.pdf").exists()


def test_missing_required_value_fails_without_adding_supplier(env):
    env.add_invoice("a.pdf", raw(supplier=None))
    env.add_invoice("b.pdf", raw(supplier="Neu AG", gross_total=None))
    s = env.run()
    assert s.failed == ["a.pdf", "b.pdf"]
    assert env.sheet("paymentMethods") == []
    assert env.sheet("overviewInvoices") == []


def test_implausible_totals_fail(env):
    known(env)
    env.add_invoice("a.pdf", raw(gross_total="1.200,00"))
    s = env.run()
    assert s.failed == ["a.pdf"]


def test_unexpected_error_does_not_stop_others(env):
    known(env)
    env.add_invoice("a.pdf", RuntimeError("boom"))
    env.add_invoice("b.pdf", raw())
    s = env.run()
    assert s.failed == ["a.pdf"]
    assert s.processed == ["b.pdf"]


def test_credit_note_is_negative(env):
    known(env)
    env.add_invoice("gs.pdf", raw(gross_total="119,00", net_total="100,00", vat_total="19,00", is_credit_note=True))
    env.run()
    assert env.cells("overviewInvoices")["F2"].value == pytest.approx(-119.0)


@pytest.mark.parametrize("number", ["RE-0001", None])
def test_interruption_between_saving_and_moving(env, monkeypatch, number):
    known(env)
    env.add_invoice("a.pdf", raw(invoice_number=number))
    original = files_module.OutFolder.move_in

    def crash(self, src, name):
        raise MoveError("simulated crash")

    monkeypatch.setattr(files_module.OutFolder, "move_in", crash)
    s = env.run()
    assert s.failed == ["a.pdf"]
    assert len(env.sheet("overviewInvoices")) == 1
    assert (env.inp / "a.pdf").exists()

    monkeypatch.setattr(files_module.OutFolder, "move_in", original)
    s = env.run()
    assert s.processed == ["a.pdf"]
    assert s.duplicates == []
    assert len(env.sheet("overviewInvoices")) == 1
    assert (env.out / "a.pdf").exists()
    assert not (env.inp / "a.pdf").exists()


def test_interruption_with_suffix_name(env, monkeypatch):
    known(env)
    (env.out / "a.pdf").write_bytes(b"older file")
    env.add_invoice("a.pdf", raw(invoice_number=None))
    original = files_module.OutFolder.move_in
    monkeypatch.setattr(files_module.OutFolder, "move_in", lambda self, src, name: (_ for _ in ()).throw(MoveError("crash")))
    env.run()
    monkeypatch.setattr(files_module.OutFolder, "move_in", original)
    s = env.run()
    assert s.processed == ["a.pdf"]
    assert (env.out / "a_1.pdf").exists()
    assert len(env.sheet("overviewInvoices")) == 1


def test_dry_run_changes_nothing(env):
    known(env)
    before = env.workbook.read_bytes()
    env.add_invoice("a.pdf", raw())
    env.add_invoice("b.pdf", raw(supplier="Neu AG"))
    s = env.run(dry_run=True)
    assert s.processed == ["a.pdf"] and s.waiting == ["b.pdf"]
    assert env.workbook.read_bytes() == before
    assert (env.inp / "a.pdf").exists()
    assert list(env.out.iterdir()) == []
    assert not (env.base / "backup").exists()


def test_backup_once_per_run_and_rotation(env):
    known(env)
    env.cfg = type(env.cfg)(**{**env.cfg.__dict__, "keep_backups": 2})
    backup = env.base / "backup"
    backup.mkdir()
    for day in ("01", "02", "03"):
        (backup / f"invoiceList_2026-12-{day}_08-00-00.xlsx").write_bytes(b"old")
    env.add_invoice("a.pdf", raw(invoice_number="1"))
    env.add_invoice("b.pdf", raw(invoice_number="2"))
    env.run()
    names = sorted(p.name for p in backup.iterdir())
    assert names == ["invoiceList_2026-12-03_08-00-00.xlsx", "invoiceList_2026-12-28_10-00-00.xlsx"]


def test_no_backup_when_nothing_changes(env):
    env.run()
    assert not (env.base / "backup").exists()


def test_unsupported_file_type_is_reported(env):
    from invoiceflow.extract import Extractor

    env.extractor = Extractor(None, dpi=200, max_page_images=3, max_text_chars=1000)
    env.add_invoice("notes.docx", None)
    s = env.run()
    assert s.failed == ["notes.docx"]
    assert (env.inp / "notes.docx").exists()


def test_workbook_with_wrong_headers_stops_run(env):
    import openpyxl

    wb = openpyxl.load_workbook(env.workbook)
    wb["overviewInvoices"]["B1"] = "Description"
    wb.save(env.workbook)
    env.add_invoice("a.pdf", raw())
    s = env.run()
    assert s.aborted and "headers" in s.aborted
    assert (env.inp / "a.pdf").exists()


def test_save_failure_stops_run(env, monkeypatch):
    from invoiceflow.workbook import InvoiceWorkbook, WorkbookError

    known(env)
    env.add_invoice("a.pdf", raw(invoice_number="1"))
    env.add_invoice("b.pdf", raw(invoice_number="2"))

    def fail(self):
        raise WorkbookError("locked")

    monkeypatch.setattr(InvoiceWorkbook, "save", fail)
    s = env.run()
    assert s.aborted
    assert s.not_handled == ["b.pdf"]
    assert (env.inp / "a.pdf").exists()


def test_ambiguous_amount_is_booked_with_warning(env, caplog):
    known(env)
    env.add_invoice("a.pdf", raw(gross_total="1.234", net_total=None, vat_total=None))
    s = env.run()
    assert s.processed == ["a.pdf"]
    assert env.cells("overviewInvoices")["F2"].value == 1234
    assert "a.pdf: gross total '1.234' is ambiguous, read as 1234. Please check." in caplog.text


def test_payment_method_dropdown_survives_saving(env):
    env.add_invoice("a.pdf", raw(supplier="Neu AG"))
    env.run()  # adds the supplier and saves the workbook
    dvs = env.cells("paymentMethods").data_validations.dataValidation
    assert len(dvs) == 1
    assert dvs[0].type == "list"
    assert dvs[0].formula1 == '"credit card,reimbursement,bank transfer,refund"'
    assert str(dvs[0].sqref) == "B2:B1048576"


FORMULAS = dict(supplier="=HYPERLINK(\"http://x\")", item="=1+1", currency="EUR", invoice_number="=A1")


def _no_formulas(path):
    import zipfile

    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            if name.startswith("xl/worksheets/"):
                assert b"<f>" not in z.read(name) and b"<f " not in z.read(name), name


def test_formula_like_values_from_invoice_are_stored_as_text(env):
    env.set_supplier(FORMULAS["supplier"], payment="credit card", booking="4400")
    env.add_invoice("=cmd.pdf", raw(**{k: v for k, v in FORMULAS.items()}))
    s = env.run()
    assert s.processed == ["=cmd.pdf"]
    ws = env.cells("overviewInvoices")
    for col, expected in (("D", "=1+1"), ("C", FORMULAS["supplier"]), ("E", "=A1"), ("A", "=cmd.pdf")):
        assert ws[f"{col}2"].value == expected
        assert ws[f"{col}2"].data_type == "s"
    _no_formulas(env.workbook)


def test_formula_like_new_supplier_is_stored_as_text(env):
    env.add_invoice("a.pdf", raw(supplier="=2*3"))
    s = env.run()
    assert s.waiting == ["a.pdf"]
    for sheet in ("paymentMethods", "bookingCodes"):
        cell = env.cells(sheet)["A2"]
        assert cell.value == "=2*3" and cell.data_type == "s"
    _no_formulas(env.workbook)


def test_negative_amount_gives_warning(env, caplog):
    known(env)
    env.add_invoice("gs.pdf", raw(invoice_number="GS-1", gross_total="-119,00", net_total="-100,00", vat_total="-19,00"))
    env.add_invoice("re.pdf", raw(invoice_number="RE-2"))
    s = env.run()
    assert s.processed == ["gs.pdf", "re.pdf"]
    assert "gs.pdf: negative amount -119.00 EUR booked in row 2 (credit note?). Please check" in caplog.text
    assert "re.pdf: negative amount" not in caplog.text


def test_negative_amount_warning_in_dry_run(env, caplog):
    known(env)
    env.add_invoice("gs.pdf", raw(gross_total="119,00", net_total="100,00", vat_total="19,00", is_credit_note=True))
    env.run(dry_run=True)
    assert "gs.pdf: negative amount -119.00 EUR would be booked in row 2" in caplog.text


def test_column_order_of_new_row(env):
    known(env)
    env.add_invoice("a.pdf", raw())
    env.run()
    ws = env.cells("overviewInvoices")
    assert [c.value for c in ws[1]] == ["File Name", "Date", "Supplier", "Item", "Invoice Number",
                                         "Amount", "Currency", "Payment Method", "Booking Code"]
    row = [c.value for c in ws[2]]
    assert row[0] == "a.pdf" and row[1] == datetime(2026, 12, 15) and row[2] == "Muster GmbH"
    assert row[3] == "Büromaterial" and row[4] == "RE-0001" and float(row[5]) == 1190.0
    assert row[6:] == ["EUR", "Überweisung", "4400"]


def test_workbook_with_old_column_order_stops_run(env):
    import openpyxl

    old = ["Date", "Item", "Supplier", "Amount", "Currency", "Payment Method", "Booking Code", "Invoice Number", "File Name"]
    wb = openpyxl.load_workbook(env.workbook)
    for i, name in enumerate(old, start=1):
        wb["overviewInvoices"].cell(1, i, name)
    wb.save(env.workbook)
    env.add_invoice("a.pdf", raw())
    s = env.run()
    assert s.aborted and "File Name" in s.aborted
    assert (env.inp / "a.pdf").exists()
