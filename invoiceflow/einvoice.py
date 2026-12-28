"""Read structured e-invoices without AI: XRechnung (UBL and CII) and ZUGFeRD/Factur-X.

ZUGFeRD/Factur-X PDFs carry a CII XML file as an embedded file; it is read with PyMuPDF.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Iterable

from .models import ExtractedInvoice

__version__ = "0.10.0"

# Typical names of the XML embedded in ZUGFeRD/Factur-X/XRechnung PDFs.
EMBEDDED_XML_NAMES = ("factur-x.xml", "zugferd-invoice.xml", "zugferd_invoice.xml", "xrechnung.xml")

CREDIT_NOTE_TYPE_CODES = {"381", "261", "396", "532"}


class EInvoiceError(Exception):
    """The XML is not a supported e-invoice."""


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _children(el: ET.Element, name: str) -> list[ET.Element]:
    return [c for c in el if _local(c.tag) == name]


def _find(el: ET.Element | None, path: str) -> ET.Element | None:
    """Namespace-agnostic path lookup, e.g. 'A/B/C' (first match at each level)."""
    if el is None:
        return None
    current = [el]
    for name in path.split("/"):
        nxt = [c for e in current for c in _children(e, name)]
        if not nxt:
            return None
        current = nxt
    return current[0]


def _find_all(el: ET.Element | None, path: str) -> list[ET.Element]:
    if el is None:
        return []
    current = [el]
    for name in path.split("/"):
        current = [c for e in current for c in _children(e, name)]
    return current


def _text(el: ET.Element | None, path: str | None = None) -> str | None:
    node = _find(el, path) if path else el
    if node is None or node.text is None:
        return None
    return node.text.strip() or None


def _amount_in_currency(nodes: Iterable[ET.Element], currency: str | None) -> str | None:
    """Pick the amount in the invoice currency (TaxTotal may appear once per currency)."""
    nodes = list(nodes)
    for n in nodes:
        if currency and n.get("currencyID") == currency and n.text:
            return n.text.strip()
    for n in nodes:
        if n.text and (n.get("currencyID") in (None, currency)):
            return n.text.strip()
    return None


def _item(names: list[str]) -> str | None:
    names = [n for n in names if n]
    if not names:
        return None
    if len(names) == 1:
        return names[0]
    return f"{names[0]} (+{len(names) - 1} more)"


def parse_einvoice_xml(data: bytes) -> ExtractedInvoice:
    """Parse CII (ZUGFeRD/Factur-X/XRechnung CII) or UBL (XRechnung UBL) XML."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise EInvoiceError(f"XML cannot be parsed: {exc}") from exc
    kind = _local(root.tag)
    if kind == "CrossIndustryInvoice":
        return _parse_cii(root)
    if kind in ("Invoice", "CreditNote"):
        return _parse_ubl(root, credit_note=(kind == "CreditNote"))
    raise EInvoiceError(f"unsupported XML document type '{kind}'")


def line_item_names(data: bytes) -> list[str]:
    """Names of all line items of a CII or UBL e-invoice (empty list if there are none)."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise EInvoiceError(f"XML cannot be parsed: {exc}") from exc
    kind = _local(root.tag)
    if kind == "CrossIndustryInvoice":
        trade = _find(root, "SupplyChainTradeTransaction")
        names = [_text(li, "SpecifiedTradeProduct/Name") for li in _find_all(trade, "IncludedSupplyChainTradeLineItem")]
    elif kind in ("Invoice", "CreditNote"):
        line_tag = "CreditNoteLine" if kind == "CreditNote" else "InvoiceLine"
        names = [_text(li, "Item/Name") for li in _find_all(root, line_tag)]
    else:
        raise EInvoiceError(f"unsupported XML document type '{kind}'")
    return [n for n in names if n]


def _parse_cii(root: ET.Element) -> ExtractedInvoice:
    doc = _find(root, "ExchangedDocument")
    trade = _find(root, "SupplyChainTradeTransaction")
    settlement = _find(trade, "ApplicableHeaderTradeSettlement")
    summation = _find(settlement, "SpecifiedTradeSettlementHeaderMonetarySummation")
    currency = _text(settlement, "InvoiceCurrencyCode")
    names = [_text(li, "SpecifiedTradeProduct/Name") for li in _find_all(trade, "IncludedSupplyChainTradeLineItem")]
    return ExtractedInvoice(
        supplier=_text(trade, "ApplicableHeaderTradeAgreement/SellerTradeParty/Name"),
        invoice_number=_text(doc, "ID"),
        invoice_date=_text(doc, "IssueDateTime/DateTimeString"),
        item=_item([n for n in names if n]),
        currency=currency,
        gross_total=_text(summation, "GrandTotalAmount"),
        net_total=_text(summation, "TaxBasisTotalAmount"),
        vat_total=_amount_in_currency(_find_all(summation, "TaxTotalAmount"), currency),
        is_credit_note=_text(doc, "TypeCode") in CREDIT_NOTE_TYPE_CODES,
    )


def _parse_ubl(root: ET.Element, credit_note: bool) -> ExtractedInvoice:
    currency = _text(root, "DocumentCurrencyCode")
    party = _find(root, "AccountingSupplierParty/Party")
    supplier = _text(party, "PartyLegalEntity/RegistrationName") or _text(party, "PartyName/Name")
    totals = _find(root, "LegalMonetaryTotal")
    line_tag = "CreditNoteLine" if credit_note else "InvoiceLine"
    names = [_text(li, "Item/Name") for li in _find_all(root, line_tag)]
    type_code = _text(root, "CreditNoteTypeCode" if credit_note else "InvoiceTypeCode")
    return ExtractedInvoice(
        supplier=supplier,
        invoice_number=_text(root, "ID"),
        invoice_date=_text(root, "IssueDate"),
        item=_item([n for n in names if n]),
        currency=currency,
        gross_total=_text(totals, "TaxInclusiveAmount"),
        net_total=_text(totals, "TaxExclusiveAmount"),
        vat_total=_amount_in_currency(_find_all(root, "TaxTotal/TaxAmount"), currency),
        is_credit_note=credit_note or type_code in CREDIT_NOTE_TYPE_CODES,
    )


def embedded_xml_from_pdf(doc) -> bytes | None:
    """Return the e-invoice XML embedded in an open PyMuPDF document, or None."""
    try:
        names = doc.embfile_names()
    except Exception:
        return None
    by_lower = {n.lower(): n for n in names}
    candidates = [by_lower[n] for n in EMBEDDED_XML_NAMES if n in by_lower]
    candidates += [n for n in names if n.lower().endswith(".xml") and n not in candidates]
    for name in candidates:
        try:
            data = doc.embfile_get(name)
            parse_einvoice_xml(data)
            return data
        except Exception:
            continue
    return None


def read_xml_file(path: Path) -> ExtractedInvoice:
    return parse_einvoice_xml(path.read_bytes())
