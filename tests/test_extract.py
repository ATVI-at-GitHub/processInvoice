"""Reading files: synthetic e-invoice XML and PDFs generated in the test, AI replaced by a fake."""

from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest

from invoiceflow.einvoice import EInvoiceError, parse_einvoice_xml
from invoiceflow.extract import ExtractionError, Extractor
from invoiceflow.models import ExtractedInvoice

__version__ = "0.10.0"

CII = """<?xml version="1.0" encoding="UTF-8"?>
<rsm:CrossIndustryInvoice xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"
  xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"
  xmlns:udt="urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100">
  <rsm:ExchangedDocument>
    <ram:ID>0047-2026</ram:ID>
    <ram:TypeCode>{type_code}</ram:TypeCode>
    <ram:IssueDateTime><udt:DateTimeString format="102">20261215</udt:DateTimeString></ram:IssueDateTime>
  </rsm:ExchangedDocument>
  <rsm:SupplyChainTradeTransaction>
    <ram:IncludedSupplyChainTradeLineItem>
      <ram:SpecifiedTradeProduct><ram:Name>Druckerpapier A4</ram:Name></ram:SpecifiedTradeProduct>
    </ram:IncludedSupplyChainTradeLineItem>
    <ram:IncludedSupplyChainTradeLineItem>
      <ram:SpecifiedTradeProduct><ram:Name>Fachbuch</ram:Name></ram:SpecifiedTradeProduct>
    </ram:IncludedSupplyChainTradeLineItem>
    <ram:ApplicableHeaderTradeAgreement>
      <ram:SellerTradeParty><ram:Name>Beispiel Bürobedarf GmbH</ram:Name></ram:SellerTradeParty>
      <ram:BuyerTradeParty><ram:Name>Testkunde</ram:Name></ram:BuyerTradeParty>
    </ram:ApplicableHeaderTradeAgreement>
    <ram:ApplicableHeaderTradeSettlement>
      <ram:InvoiceCurrencyCode>EUR</ram:InvoiceCurrencyCode>
      <ram:SpecifiedTradeSettlementHeaderMonetarySummation>
        <ram:TaxBasisTotalAmount>200.00</ram:TaxBasisTotalAmount>
        <ram:TaxTotalAmount currencyID="EUR">26.00</ram:TaxTotalAmount>
        <ram:GrandTotalAmount>226.00</ram:GrandTotalAmount>
      </ram:SpecifiedTradeSettlementHeaderMonetarySummation>
    </ram:ApplicableHeaderTradeSettlement>
  </rsm:SupplyChainTradeTransaction>
</rsm:CrossIndustryInvoice>
"""

UBL = """<?xml version="1.0" encoding="UTF-8"?>
<{root} xmlns="urn:oasis:names:specification:ubl:schema:xsd:{root}-2"
  xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
  xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
  <cbc:ID>00815</cbc:ID>
  <cbc:IssueDate>2026-12-01</cbc:IssueDate>
  <cbc:DocumentCurrencyCode>EUR</cbc:DocumentCurrencyCode>
  <cac:AccountingSupplierParty><cac:Party>
    <cac:PartyName><cac:Name>Handelsname</cac:Name></cac:PartyName>
    <cac:PartyLegalEntity><cbc:RegistrationName>Beispiel Software AG</cbc:RegistrationName></cac:PartyLegalEntity>
  </cac:Party></cac:AccountingSupplierParty>
  <cac:TaxTotal><cbc:TaxAmount currencyID="EUR">19.00</cbc:TaxAmount></cac:TaxTotal>
  <cac:LegalMonetaryTotal>
    <cbc:TaxExclusiveAmount currencyID="EUR">100.00</cbc:TaxExclusiveAmount>
    <cbc:TaxInclusiveAmount currencyID="EUR">119.00</cbc:TaxInclusiveAmount>
    <cbc:PayableAmount currencyID="EUR">119.00</cbc:PayableAmount>
  </cac:LegalMonetaryTotal>
  <cac:{line}><cac:Item><cbc:Name>Softwarelizenz</cbc:Name></cac:Item></cac:{line}>
</{root}>
"""


class FakeModel:
    def __init__(self, answer: ExtractedInvoice | None = None):
        self.answer = answer or ExtractedInvoice(
            supplier="Fake KI GmbH", invoice_number="K-1", invoice_date="01.12.2026", item="Beratung",
            currency="EUR", gross_total="119,00", net_total="100,00", vat_total="19,00")
        self.calls: list[tuple[str | None, int]] = []
        self.item_requests: list[str] = []

    def summarize_items(self, item_text):
        self.item_requests.append(item_text)
        return "Office supplies and books"

    def extract(self, text, images):
        self.calls.append((text, len(images)))
        return self.answer


def extractor(model=None) -> Extractor:
    return Extractor(model, dpi=50, max_page_images=3, max_text_chars=5000, sleep=lambda seconds: None)


def test_cii_xml():
    r = parse_einvoice_xml(CII.format(type_code="380").encode())
    assert r.supplier == "Beispiel Bürobedarf GmbH"
    assert r.invoice_number == "0047-2026"
    assert r.invoice_date == "20261215"
    assert r.item == "Druckerpapier A4 (+1 more)"
    assert (r.gross_total, r.net_total, r.vat_total) == ("226.00", "200.00", "26.00")
    assert not r.is_credit_note


def test_cii_credit_note():
    assert parse_einvoice_xml(CII.format(type_code="381").encode()).is_credit_note


def test_ubl_invoice_and_credit_note():
    r = parse_einvoice_xml(UBL.format(root="Invoice", line="InvoiceLine").encode())
    assert (r.supplier, r.invoice_number, r.invoice_date) == ("Beispiel Software AG", "00815", "2026-12-01")
    assert (r.gross_total, r.net_total, r.vat_total, r.item) == ("119.00", "100.00", "19.00", "Softwarelizenz")
    c = parse_einvoice_xml(UBL.format(root="CreditNote", line="CreditNoteLine").encode())
    assert c.is_credit_note and c.item == "Softwarelizenz"


def test_unknown_xml_rejected():
    with pytest.raises(EInvoiceError):
        parse_einvoice_xml(b"<order/>")
    with pytest.raises(EInvoiceError):
        parse_einvoice_xml(b"not xml")


def test_xml_file_without_ai(tmp_path):
    p = tmp_path / "x.xml"
    p.write_text(CII.format(type_code="380"), encoding="utf-8")
    model = FakeModel()
    res = extractor(model).extract(p)
    assert res.source == "e-invoice" and model.calls == []
    assert res.raw.item == "Office supplies and books" and res.warnings == []
    assert model.item_requests == ["- Druckerpapier A4\n- Fachbuch"]
    assert res.raw.supplier == "Beispiel Bürobedarf GmbH"  # all other values exactly from the XML


def make_pdf(path: Path, pages: int = 1, text: str | None = None, xml: bytes | None = None) -> Path:
    doc = pymupdf.open()
    for i in range(pages):
        page = doc.new_page()
        if text:
            page.insert_text((72, 72), f"Seite {i + 1} von {pages}")
            page.insert_text((72, 100), text)
        else:
            page.draw_rect(pymupdf.Rect(72, 72, 300, 200), color=(0, 0, 0), fill=(0.5, 0.5, 0.5))
    if xml:
        doc.embfile_add("factur-x.xml", xml)
    doc.save(path)
    return path


LONG_TEXT = "Synthetische Rechnung Muster GmbH, Rechnungsnummer 4711, Gesamtbetrag 119,00 EUR inkl. MwSt"


def test_zugferd_pdf_read_without_ai(tmp_path):
    p = make_pdf(tmp_path / "z.pdf", text=LONG_TEXT, xml=CII.format(type_code="380").encode())
    model = FakeModel()
    res = extractor(model).extract(p)
    assert res.source == "e-invoice" and res.raw.invoice_number == "0047-2026"
    assert model.calls == [] and res.raw.item == "Office supplies and books"


def test_incomplete_embedded_xml_completed_by_ai(tmp_path):
    xml = CII.format(type_code="380").replace("<ram:Name>Druckerpapier A4</ram:Name>", "").replace(
        "<ram:Name>Fachbuch</ram:Name>", "").encode()
    p = make_pdf(tmp_path / "z.pdf", text=LONG_TEXT, xml=xml)
    res = extractor(FakeModel()).extract(p)
    assert res.source == "e-invoice+ai"
    assert res.raw.invoice_number == "0047-2026"  # from XML
    assert res.raw.item == "Beratung"              # from AI


def test_pdf_with_text_layer_sends_text_and_first_and_last_page(tmp_path):
    p = make_pdf(tmp_path / "t.pdf", pages=4, text=LONG_TEXT)
    model = FakeModel()
    extractor(model).extract(p)
    text, n_images = model.calls[0]
    assert "Rechnungsnummer 4711" in text and n_images == 2


def test_single_page_pdf_with_text_layer_sends_one_image(tmp_path):
    p = make_pdf(tmp_path / "t.pdf", pages=1, text=LONG_TEXT)
    model = FakeModel()
    extractor(model).extract(p)
    assert model.calls[0][1] == 1


def test_long_text_keeps_beginning_and_end_and_warns(tmp_path, caplog):
    import logging

    pages = 40
    p = make_pdf(tmp_path / "long.pdf", pages=pages, text=LONG_TEXT)
    model = FakeModel()
    with caplog.at_level(logging.WARNING, logger="invoiceflow.extract"):
        Extractor(model, dpi=50, max_page_images=3, max_text_chars=1000).extract(p)
    text = model.calls[0][0]
    assert len(text) <= 1000
    assert "Seite 1" in text and f"Seite {pages}" in text
    assert "Seite 20 " not in text and "middle part of the text omitted" in text
    assert "long.pdf: text layer has" in caplog.text
    assert "Rechnungsnummer" not in caplog.text  # no invoice text in the log


def test_shorten_text_limits():
    from invoiceflow.extract import shorten_text

    assert shorten_text("abc", 10) == "abc"
    short = shorten_text("A" * 500 + "Z" * 500, 100)
    assert len(short) <= 100 and short.startswith("A") and short.endswith("Z")


def test_scanned_pdf_sends_page_images(tmp_path):
    p = make_pdf(tmp_path / "s.pdf", pages=5)
    model = FakeModel()
    extractor(model).extract(p)
    assert model.calls == [(None, 3)]


def test_image_file(tmp_path):
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 400, 300), False)
    pix.clear_with(200)
    p = tmp_path / "photo.png"
    pix.save(str(p))
    model = FakeModel()
    extractor(model).extract(p)
    assert model.calls == [(None, 1)]


def test_broken_files(tmp_path):
    bad_pdf = tmp_path / "bad.pdf"
    bad_pdf.write_bytes(b"this is not a pdf")
    with pytest.raises(ExtractionError):
        extractor(FakeModel()).extract(bad_pdf)
    bad_png = tmp_path / "bad.jpg"
    bad_png.write_bytes(b"nope")
    with pytest.raises(ExtractionError):
        extractor(FakeModel()).extract(bad_png)
    with pytest.raises(ExtractionError):
        extractor(FakeModel()).extract(tmp_path / "letter.docx")


def test_model_error_becomes_extraction_error(tmp_path):
    class Broken:
        def extract(self, text, images):
            raise ConnectionError("down")

    p = make_pdf(tmp_path / "t.pdf", text=LONG_TEXT)
    with pytest.raises(ExtractionError, match="ConnectionError"):
        extractor(Broken()).extract(p)


def test_prompt_rules_for_item():
    from invoiceflow.extract import ITEM_PROMPT, PROMPT

    for prompt in (PROMPT, ITEM_PROMPT):
        assert "a summary in English of what the whole invoice is for, max. 6 words" in prompt
        assert "Translate if the invoice is in another language" in prompt
        assert "'Office furniture and equipment'" in prompt
    assert "item is the only field that is summarized and translated" in PROMPT
    assert "including the supplier name" in PROMPT and "stay exactly as printed" in PROMPT
    schema = ExtractedInvoice.model_json_schema()
    assert "English" in schema["properties"]["item"]["description"]
    assert "6 words" in schema["properties"]["item"]["description"]


def test_item_summary_failure_keeps_xml_text_with_warning(tmp_path):
    class Failing(FakeModel):
        def summarize_items(self, item_text):
            raise ConnectionError("refused")

    p = tmp_path / "x.xml"
    p.write_text(CII.format(type_code="380"), encoding="utf-8")
    res = extractor(Failing()).extract(p)
    assert res.raw.item == "Druckerpapier A4 (+1 more)"
    assert res.warnings == ["item text not translated, please check"]


def test_model_not_available_skips_item_request(tmp_path):
    model = FakeModel()
    ex = extractor(model)
    ex.model_available = False
    p = tmp_path / "x.xml"
    p.write_text(CII.format(type_code="380"), encoding="utf-8")
    res = ex.extract(p)
    assert model.item_requests == [] and res.warnings == ["item text not translated, please check"]


def test_incomplete_xml_uses_english_item_from_ai(tmp_path):
    xml = CII.format(type_code="380").replace("<ram:InvoiceCurrencyCode>EUR</ram:InvoiceCurrencyCode>", "").encode()
    p = make_pdf(tmp_path / "z.pdf", text=LONG_TEXT, xml=xml)
    res = extractor(FakeModel()).extract(p)
    assert res.source == "e-invoice+ai"
    assert res.raw.item == "Beratung"                  # English summary from the AI wins over XML item names
    assert res.raw.invoice_number == "0047-2026"       # other values still from the XML


def test_ai_need(tmp_path):
    ex = extractor(FakeModel())
    xml = tmp_path / "x.xml"
    xml.write_text(CII.format(type_code="380"), encoding="utf-8")
    assert ex.ai_need(xml) == "item"
    assert ex.ai_need(make_pdf(tmp_path / "z.pdf", text=LONG_TEXT, xml=CII.format(type_code="380").encode())) == "item"
    assert ex.ai_need(make_pdf(tmp_path / "t.pdf", text=LONG_TEXT)) == "full"
    (tmp_path / "o.xml").write_text("<order/>")
    assert ex.ai_need(tmp_path / "o.xml") is None
