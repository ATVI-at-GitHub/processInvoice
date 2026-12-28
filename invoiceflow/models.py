"""Extracted invoice data and the plausibility checks that turn it into a bookable invoice."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import product
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field

from .parsing import AmbiguousValue, ParseError, parse_amount, parse_currency, parse_date

__version__ = "0.10.0"

MAX_ITEM_LENGTH = 120


class ExtractedInvoice(BaseModel):
    """Raw values as read from the invoice (by the AI model or from e-invoice XML).

    Amounts and dates are strings exactly as printed; they are parsed in Python with
    Decimal, never by the model. Missing values are null.
    """

    supplier: str | None = Field(None, description="Name of the company that issued the invoice (seller), not the recipient")
    invoice_number: str | None = Field(None, description="Invoice number exactly as printed, or null if none is printed")
    invoice_date: str | None = Field(None, description="Invoice date exactly as printed")
    item: str | None = Field(None, description="Summary in English of what the whole invoice is for, max. 6 words (translated if needed)")
    currency: str | None = Field(None, description="Currency as printed, e.g. EUR or €")
    gross_total: str | None = Field(None, description="Total amount including VAT, exactly as printed")
    net_total: str | None = Field(None, description="Total amount without VAT, exactly as printed, or null")
    vat_total: str | None = Field(None, description="Total VAT amount as printed, or null if not printed as one total")
    is_credit_note: bool = Field(False, description="True if the document is a credit note (Gutschrift, Rechnungskorrektur, Storno)")


@dataclass(frozen=True)
class Invoice:
    """A checked invoice, ready for the workbook."""

    supplier: str
    invoice_number: str | None
    invoice_date: date
    item: str
    currency: str
    gross: Decimal
    net: Decimal | None
    vat: Decimal | None
    warnings: tuple[str, ...] = ()


class InvoiceCheckError(Exception):
    """Required values are missing, unreadable or implausible."""

    def __init__(self, problems: list[str], supplier: str | None = None):
        super().__init__("; ".join(problems))
        self.problems = problems
        self.supplier = supplier


def _clean(text: str | None) -> str | None:
    if text is None:
        return None
    text = " ".join(str(text).split())
    return text or None


_UNKNOWN = {"unknown", "unbekannt", "n/a", "none", "null", "-", "?"}


def check_invoice(
    raw: ExtractedInvoice,
    *,
    today: date,
    tolerance: Decimal,
    require_net_and_vat: bool,
    max_age_years: int,
) -> Invoice:
    """Validate raw values. Raises InvoiceCheckError listing every problem found.

    Ambiguous values (e.g. '1.234', '05/06/2026') do not fail: the reading that passes
    the plausibility checks is used (default reading first), and a warning is added.
    """
    problems: list[str] = []
    warnings: list[str] = []

    supplier = _clean(raw.supplier)
    if supplier is None or supplier.lower() in _UNKNOWN:
        supplier = None
        problems.append("supplier missing or unreadable")

    number = _clean(raw.invoice_number)
    if number is not None and number.lower() in _UNKNOWN:
        number = None

    item = _clean(raw.item)
    if item is None or item.lower() in _UNKNOWN:
        problems.append("item missing")
    elif len(item) > MAX_ITEM_LENGTH:
        item = item[: MAX_ITEM_LENGTH - 1].rstrip() + "…"

    def date_problem(d: date) -> str | None:
        if d > today:
            return "invoice date is in the future"
        if d.year < today.year - max_age_years:
            return "invoice date is implausibly old"
        return None

    inv_date: date | None = None
    printed_date = _clean(raw.invoice_date)
    try:
        options = [parse_date(printed_date)]
    except AmbiguousValue as exc:
        options = [exc.default, exc.alternative]
    except ParseError as exc:
        options = []
        problems.append(f"date: {exc}")
    if options:
        inv_date = next((d for d in options if date_problem(d) is None), options[0])
        if (p := date_problem(inv_date)) is not None:
            problems.append(p)
        if len(options) > 1:
            warnings.append(f"invoice date {printed_date!r} is ambiguous, read as {inv_date:%d.%m.%Y}")

    currency: str | None = None
    try:
        currency = parse_currency(_clean(raw.currency))
    except ParseError as exc:
        problems.append(f"currency: {exc}")

    ambiguous: dict[str, str] = {}

    def amount(name: str, value: str | None, required: bool) -> list[Decimal] | None:
        """All possible readings, default first; None if missing or unreadable."""
        if _clean(value) is None:
            if required:
                problems.append(f"{name} missing")
            return None
        try:
            options = [parse_amount(value)]
        except AmbiguousValue as exc:
            ambiguous[name] = value
            options = [exc.default, exc.alternative]
        except ParseError as exc:
            problems.append(f"{name}: {exc}")
            return None
        if raw.is_credit_note:
            # Credit notes are booked as negative amounts.
            options = [-abs(o) for o in options]
        return options

    gross_opts = amount("gross total", raw.gross_total, True)
    net_opts = amount("net total", raw.net_total, require_net_and_vat)
    vat_opts = amount("VAT total", raw.vat_total, require_net_and_vat)

    gross = gross_opts[0] if gross_opts else None
    net = net_opts[0] if net_opts else None
    vat = vat_opts[0] if vat_opts else None
    if gross_opts and net_opts and vat_opts:
        # Pick the first combination of readings that adds up (defaults are tried first).
        for g, n, v in product(gross_opts, net_opts, vat_opts):
            if abs(n + v - g) <= tolerance:
                gross, net, vat = g, n, v
                break
    for name, value in (("gross total", gross), ("net total", net), ("VAT total", vat)):
        if name in ambiguous:
            warnings.append(f"{name} {ambiguous[name]!r} is ambiguous, read as {value}")

    if gross is not None and gross == 0:
        problems.append("gross total is zero")

    if gross is not None and net is not None and vat is not None:
        if abs(net + vat - gross) > tolerance:
            problems.append(f"net + VAT does not equal gross ({net} + {vat} != {gross})")
    if gross is not None and net is not None and abs(net) > abs(gross) + tolerance and (vat is None or vat >= 0):
        problems.append("net total is larger than gross total")

    if problems:
        raise InvoiceCheckError(problems, supplier)

    assert supplier and item and inv_date and currency and gross is not None
    return Invoice(
        supplier=supplier,
        invoice_number=number,
        invoice_date=inv_date,
        item=item,
        currency=currency,
        gross=gross.quantize(Decimal("0.01")),
        net=net,
        vat=vat,
        warnings=tuple(warnings),
    )
