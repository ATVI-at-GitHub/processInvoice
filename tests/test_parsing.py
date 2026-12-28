from datetime import date
from decimal import Decimal

import pytest

from invoiceflow.models import InvoiceCheckError, check_invoice
from invoiceflow.parsing import AmbiguousValue, ParseError, parse_amount, parse_currency, parse_date
from invoiceflow.suppliers import is_similar, normalize_name

from .conftest import raw

__version__ = "0.9.1"


@pytest.mark.parametrize("text, expected", [
    ("1.234,56", "1234.56"),
    ("1,234.56", "1234.56"),
    ("1234,56", "1234.56"),
    ("1234.56", "1234.56"),
    ("12,5", "12.5"),
    ("1.234.567,89", "1234567.89"),
    ("1.234.567", "1234567"),
    ("-1.234,56", "-1234.56"),
    ("1.234,56-", "-1234.56"),
    ("(1,234.56)", "-1234.56"),
    ("€ 1.234,56", "1234.56"),
    ("1 234,56 EUR", "1234.56"),
    ("0,123", "0.123"),
    ("119", "119"),
])
def test_parse_amount(text, expected):
    assert parse_amount(text) == Decimal(expected)


@pytest.mark.parametrize("text", ["", "abc", "1,2,3", "1.23.4", "12.34,5.6"])
def test_parse_amount_rejects_invalid(text):
    with pytest.raises(ParseError):
        parse_amount(text)


@pytest.mark.parametrize("text, default, alternative", [
    ("1.234", "1234", "1.234"),
    ("1,234", "1234", "1.234"),
    ("-12,500", "-12500", "-12.500"),
])
def test_parse_amount_ambiguous(text, default, alternative):
    with pytest.raises(AmbiguousValue) as exc:
        parse_amount(text)
    assert exc.value.default == Decimal(default)
    assert exc.value.alternative == Decimal(alternative)


def test_four_digits_before_separator_is_not_ambiguous():
    assert parse_amount("1234,567") == Decimal("1234.567")


@pytest.mark.parametrize("text, expected", [
    ("31.12.2026", date(2026, 12, 31)),
    ("1.2.26", date(2026, 2, 1)),
    ("2026-12-31", date(2026, 12, 31)),
    ("20261231", date(2026, 12, 31)),
    ("31. Dezember 2026", date(2026, 12, 31)),
    ("3. März 2026", date(2026, 3, 3)),
    ("December 31, 2026", date(2026, 12, 31)),
    ("31 Dec 2026", date(2026, 12, 31)),
    ("31/12/2026", date(2026, 12, 31)),
    ("12/31/2026", date(2026, 12, 31)),
])
def test_parse_date(text, expected):
    assert parse_date(text) == expected


@pytest.mark.parametrize("text", ["31.02.2026", "next week", ""])
def test_parse_date_rejects(text):
    with pytest.raises(ParseError):
        parse_date(text)


def test_parse_date_ambiguous():
    with pytest.raises(AmbiguousValue) as exc:
        parse_date("05/06/2026")
    assert exc.value.default == date(2026, 6, 5)
    assert exc.value.alternative == date(2026, 5, 6)


def test_parse_currency():
    assert parse_currency("€") == "EUR"
    assert parse_currency(" eur ") == "EUR"
    with pytest.raises(ParseError):
        parse_currency("Euro")


def check(**kw):
    return check_invoice(raw(**kw), today=date(2026, 12, 28), tolerance=Decimal("0.02"),
                         require_net_and_vat=False, max_age_years=10)


def test_check_invoice_ok():
    inv = check()
    assert inv.gross == Decimal("1190.00") and inv.currency == "EUR"


def test_check_invoice_several_vat_rates():
    inv = check(gross_total="226,00", net_total="200,00", vat_total="26,00")
    assert inv.gross == Decimal("226.00")


def test_check_credit_note_negative_amounts():
    inv = check(gross_total="119,00", net_total="100,00", vat_total="19,00", is_credit_note=True)
    assert inv.gross == Decimal("-119.00")
    inv = check(gross_total="-119,00", net_total="-100,00", vat_total="-19,00")
    assert inv.gross == Decimal("-119.00")


@pytest.mark.parametrize("kw, fragment", [
    ({"gross_total": "1.200,00"}, "net + VAT"),
    ({"invoice_date": "15.12.2027"}, "future"),
    ({"invoice_date": "15.12.2001"}, "old"),
    ({"currency": None}, "currency"),
    ({"item": "  "}, "item"),
    ({"supplier": "unknown"}, "supplier"),
    ({"gross_total": "0,00", "net_total": None, "vat_total": None}, "zero"),
])
def test_check_invoice_problems(kw, fragment):
    with pytest.raises(InvoiceCheckError) as exc:
        check(**kw)
    assert fragment in str(exc.value)


def test_check_requires_net_and_vat_when_configured():
    with pytest.raises(InvoiceCheckError):
        check_invoice(raw(net_total=None), today=date(2026, 12, 28), tolerance=Decimal("0.02"),
                      require_net_and_vat=True, max_age_years=10)
    assert check(net_total=None).net is None


def test_ambiguous_amount_default_reading_with_warning():
    inv = check(gross_total="1.234", net_total=None, vat_total=None)
    assert inv.gross == Decimal("1234.00")
    assert inv.warnings == ("gross total '1.234' is ambiguous, read as 1234",)


def test_ambiguous_amount_resolved_by_net_and_vat():
    # 1,190 can only be 1.19 if net 1,00 + VAT 0,19 must add up.
    inv = check(gross_total="1,190", net_total="1,00", vat_total="0,19")
    assert inv.gross == Decimal("1.19")
    assert "read as 1.190" in inv.warnings[0]


def test_ambiguous_amount_that_never_adds_up_still_fails():
    with pytest.raises(InvoiceCheckError):
        check(gross_total="1.234", net_total="500,00", vat_total="95,00")


def test_ambiguous_date_day_first_with_warning():
    inv = check(invoice_date="05/06/2026")
    assert inv.invoice_date == date(2026, 6, 5)
    assert "ambiguous" in inv.warnings[0]


def test_ambiguous_date_uses_other_order_if_default_is_in_future():
    inv = check_invoice(raw(invoice_date="11/12/2026"), today=date(2026, 11, 20), tolerance=Decimal("0.02"),
                        require_net_and_vat=False, max_age_years=10)
    # Day first = 11 December 2026 (future on 20.11.2026) -> month first = 12 November 2026.
    assert inv.invoice_date == date(2026, 11, 12)


def test_long_item_is_shortened():
    assert len(check(item="x " * 200).item) <= 120


def test_supplier_names():
    assert normalize_name("  Muster   GmbH ") == normalize_name("muster gmbh")
    assert is_similar("muster gmbh", "muster gmbh & co. kg")
    assert is_similar("muster gmbh", "mustr gmbh")
    assert not is_similar("muster gmbh", "beispiel ag")
