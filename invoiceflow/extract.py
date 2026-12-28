"""Turn an invoice file into ExtractedInvoice: e-invoice XML first, otherwise the local AI model."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from .einvoice import EInvoiceError, embedded_xml_from_pdf, parse_einvoice_xml
from .models import ExtractedInvoice

__version__ = "0.1.0"

log = logging.getLogger("invoiceflow.extract")

SUPPORTED_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg", ".xml"}
MIN_TEXT_LAYER_CHARS = 50
OMITTED_MARKER = "\n\n[... middle part of the text omitted ...]\n\n"


def shorten_text(text: str, max_chars: int) -> str:
    """Keep the beginning (supplier, number, date) and the end (totals) of a long text."""
    if len(text) <= max_chars:
        return text
    keep = max(max_chars - len(OMITTED_MARKER), 2)
    head = keep // 2
    return text[:head] + OMITTED_MARKER + text[len(text) - (keep - head):]

PROMPT = """You read one invoice and return its data as JSON.

Rules:
- supplier: the company or person that ISSUED the invoice (the seller), not the recipient.
- invoice_number: exactly as printed (keep leading zeros, letters, dashes). null if none is printed.
- invoice_date: the invoice date exactly as printed (not the delivery or due date).
- item: a very short description of what was invoiced (max. 10 words), in the language of the invoice.
- currency: as printed, e.g. EUR or €.
- gross_total: the total amount INCLUDING VAT, exactly as printed, including any minus sign.
- net_total: the total amount WITHOUT VAT, exactly as printed. null if not printed.
- vat_total: the total VAT amount as printed. If there are several VAT rates and no total VAT is printed, null.
- is_credit_note: true if the document is a credit note (Gutschrift, Rechnungskorrektur, Storno, credit note).
- Never calculate, convert or guess values. If a value is not clearly readable, return null.
"""


class ExtractionError(Exception):
    """The file could not be read."""


class InvoiceModel(Protocol):
    """Interface to the AI model. Tests use a fake implementation."""

    def extract(self, text: str | None, images: list[bytes]) -> ExtractedInvoice: ...


@dataclass
class ExtractionResult:
    raw: ExtractedInvoice
    source: str  # "e-invoice", "e-invoice+ai", "ai"


def _missing_required(raw: ExtractedInvoice) -> list[str]:
    fields = ("supplier", "invoice_date", "item", "currency", "gross_total")
    return [f for f in fields if not getattr(raw, f)]


def _merge(primary: ExtractedInvoice, secondary: ExtractedInvoice) -> ExtractedInvoice:
    """Values from primary (e-invoice XML) win; secondary (AI) only fills gaps."""
    data = primary.model_dump()
    for key, value in secondary.model_dump().items():
        if key != "is_credit_note" and data.get(key) in (None, ""):
            data[key] = value
    return ExtractedInvoice(**data)


class Extractor:
    def __init__(self, model: InvoiceModel | None, *, dpi: int, max_page_images: int, max_text_chars: int):
        self.model = model
        self.dpi = dpi
        self.max_page_images = max_page_images
        self.max_text_chars = max_text_chars

    def extract(self, path: Path) -> ExtractionResult:
        suffix = path.suffix.lower()
        if suffix not in SUPPORTED_SUFFIXES:
            raise ExtractionError(f"unsupported file type '{path.suffix}'")
        if suffix == ".xml":
            try:
                return ExtractionResult(parse_einvoice_xml(path.read_bytes()), "e-invoice")
            except EInvoiceError as exc:
                raise ExtractionError(str(exc)) from exc
        if suffix == ".pdf":
            return self._extract_pdf(path)
        return self._extract_image(path)

    def _ask_model(self, name: str, text: str | None, images: list[bytes]) -> ExtractedInvoice:
        if self.model is None:
            raise ExtractionError("no AI model configured")
        if text and len(text) > self.max_text_chars:
            log.warning("%s: text layer has %d characters, more than max_text_chars (%d); "
                        "the middle part is not sent to the model.", name, len(text), self.max_text_chars)
            text = shorten_text(text, self.max_text_chars)
        try:
            return self.model.extract(text, images)
        except ExtractionError:
            raise
        except Exception as exc:
            raise ExtractionError(f"AI model call failed ({type(exc).__name__})") from exc

    def _pages_to_render(self, page_count: int) -> list[int]:
        n = self.max_page_images
        if page_count <= n:
            return list(range(page_count))
        # Totals are usually on the last page: send the first pages and the last one.
        return list(range(n - 1)) + [page_count - 1]

    def _extract_pdf(self, path: Path) -> ExtractionResult:
        import pymupdf

        try:
            doc = pymupdf.open(path)
        except Exception as exc:
            raise ExtractionError(f"PDF cannot be opened ({type(exc).__name__})") from exc
        with doc:
            if doc.needs_pass:
                raise ExtractionError("PDF is password protected")
            if doc.page_count == 0:
                raise ExtractionError("PDF has no pages")

            xml = embedded_xml_from_pdf(doc)
            xml_raw = parse_einvoice_xml(xml) if xml else None
            if xml_raw is not None and not _missing_required(xml_raw):
                return ExtractionResult(xml_raw, "e-invoice")

            text = "\n\n".join(page.get_text() for page in doc).strip()
            has_text = len(text) >= MIN_TEXT_LAYER_CHARS
            if has_text:
                # Text plus page images: the first page shows who issued the invoice,
                # the last page usually holds the totals.
                pages = [0] if doc.page_count == 1 else [0, doc.page_count - 1]
            else:
                pages = self._pages_to_render(doc.page_count)
            images = [doc[i].get_pixmap(dpi=self.dpi).tobytes("png") for i in pages]

        ai_raw = self._ask_model(path.name, text if has_text else None, images)
        if xml_raw is not None:
            return ExtractionResult(_merge(xml_raw, ai_raw), "e-invoice+ai")
        return ExtractionResult(ai_raw, "ai")

    def _extract_image(self, path: Path) -> ExtractionResult:
        import pymupdf

        try:
            pix = pymupdf.Pixmap(str(path))
        except Exception as exc:
            raise ExtractionError(f"image cannot be read ({type(exc).__name__})") from exc
        if pix.width < 100 or pix.height < 100:
            raise ExtractionError("image is too small to be an invoice")
        return ExtractionResult(self._ask_model(path.name, None, [path.read_bytes()]), "ai")


class OllamaModel:
    """The real model: a local Ollama server. Not testable in the development VM."""

    def __init__(self, *, endpoint: str, model: str, num_ctx: int, timeout: float):
        import ollama

        self._client = ollama.Client(host=endpoint, timeout=timeout)
        self.model = model
        self.num_ctx = num_ctx

    def extract(self, text: str | None, images: list[bytes]) -> ExtractedInvoice:
        content = PROMPT
        if text:
            content += "\nText layer of the invoice:\n<<<\n" + text + "\n>>>\n"
        message: dict = {"role": "user", "content": content}
        if images:
            message["images"] = images
        response = self._client.chat(
            model=self.model,
            messages=[message],
            format=ExtractedInvoice.model_json_schema(),
            think=False,
            options={"temperature": 0, "num_ctx": self.num_ctx},
        )
        try:
            return ExtractedInvoice.model_validate_json(response.message.content)
        except Exception as exc:
            raise ExtractionError("AI answer does not match the expected format") from exc

    def check(self) -> tuple[bool, str]:
        """Is the server reachable and the model installed?"""
        try:
            listing = self._client.list()
        except Exception as exc:
            return False, f"Ollama not reachable ({type(exc).__name__}: {exc})"
        names = {m.model for m in listing.models}
        wanted = {self.model, f"{self.model}:latest"}
        if names & wanted:
            return True, f"Ollama reachable, model '{self.model}' installed"
        return False, f"Ollama reachable, but model '{self.model}' is not installed (installed: {', '.join(sorted(names)) or 'none'})"
