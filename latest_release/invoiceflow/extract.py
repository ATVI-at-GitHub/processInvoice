"""Turn an invoice file into ExtractedInvoice: e-invoice XML first, otherwise the local AI model."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Protocol

from pydantic import BaseModel, Field

from .einvoice import EInvoiceError, embedded_xml_from_pdf, line_item_names, parse_einvoice_xml
from .models import ExtractedInvoice

__version__ = "0.10.0"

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

ITEM_RULE = (
    "item: a summary in English of what the whole invoice is for, max. 6 words. "
    "Translate if the invoice is in another language. No quantities, sizes, prices, brand details "
    "or lists of single items. If there are many different items, name the overall category. "
    "Examples of the style: 'Office furniture and equipment', 'Food and drinks for event', "
    "'Cloud storage and licences'."
)

PROMPT = f"""You read one invoice and return its data as JSON.

Rules:
- supplier: the company or person that ISSUED the invoice (the seller), not the recipient.
- invoice_number: exactly as printed (keep leading zeros, letters, dashes). null if none is printed.
- invoice_date: the invoice date exactly as printed (not the delivery or due date).
- {ITEM_RULE}
- currency: as printed, e.g. EUR or €.
- gross_total: the total amount INCLUDING VAT, exactly as printed, including any minus sign.
- net_total: the total amount WITHOUT VAT, exactly as printed. null if not printed.
- vat_total: the total VAT amount as printed. If there are several VAT rates and no total VAT is printed, null.
- is_credit_note: true if the document is a credit note (Gutschrift, Rechnungskorrektur, Storno, credit note).
- item is the only field that is summarized and translated. All other fields, including the supplier name,
  stay exactly as printed. Never calculate, convert or guess values. If a value is not clearly readable, return null.
"""

ITEM_PROMPT = f"""Below are the line item names of one invoice. Return JSON with one field.

- {ITEM_RULE}

Line items:
"""

ITEM_NOT_TRANSLATED = "item text not translated, please check"
MAX_ITEM_NAMES = 50


class ItemSummary(BaseModel):
    """Answer format of the text-only item request for e-invoices."""

    item: str = Field(description="Summary in English of what the whole invoice is for, max. 6 words")


RETRY_DELAY_SECONDS = 10
WARM_UP_RETRIES = 2


class ExtractionError(Exception):
    """The file could not be read."""


class ModelUnavailable(ExtractionError):
    """The AI model did not answer (server error, connection error or timeout), even after a retry."""


class InvoiceModel(Protocol):
    """Interface to the AI model. Tests use a fake implementation."""

    def extract(self, text: str | None, images: list[bytes]) -> ExtractedInvoice: ...

    def warm_up(self) -> None: ...

    def summarize_items(self, item_text: str) -> str: ...


def model_error_text(exc: BaseException) -> str | None:
    """Short description (status code and message) if `exc` means the model server is not
    working (Ollama ResponseError, connection error, timeout); None for other errors.
    Never contains invoice text: only Ollama's and the network's own messages."""
    try:
        from ollama import ResponseError
    except ImportError:  # pragma: no cover
        ResponseError = ()
    try:
        from httpx import TransportError
    except ImportError:  # pragma: no cover
        TransportError = ()
    if ResponseError and isinstance(exc, ResponseError):
        return f"status {exc.status_code}: {str(exc.error)[:300]}"
    if isinstance(exc, (ConnectionError, TimeoutError)) or (TransportError and isinstance(exc, TransportError)):
        return f"{type(exc).__name__}: {str(exc)[:300]}"
    return None


@dataclass
class ExtractionResult:
    raw: ExtractedInvoice
    source: str  # "e-invoice", "e-invoice+ai", "ai"
    warnings: list[str] = field(default_factory=list)


def _missing_required(raw: ExtractedInvoice) -> list[str]:
    fields = ("supplier", "invoice_date", "item", "currency", "gross_total")
    return [f for f in fields if not getattr(raw, f)]


def _merge(primary: ExtractedInvoice, secondary: ExtractedInvoice) -> ExtractedInvoice:
    """Values from primary (e-invoice XML) win; secondary (AI) only fills gaps.
    Exception: item comes from the AI, because only the AI gives the English summary."""
    data = primary.model_dump()
    for key, value in secondary.model_dump().items():
        if key == "is_credit_note":
            continue
        if data.get(key) in (None, "") or (key == "item" and value):
            data[key] = value
    return ExtractedInvoice(**data)


class Extractor:
    def __init__(self, model: InvoiceModel | None, *, dpi: int, max_page_images: int, max_text_chars: int,
                 sleep: Callable[[float], None] = time.sleep, retry_delay: float = RETRY_DELAY_SECONDS):
        self.model = model
        self.dpi = dpi
        self.max_page_images = max_page_images
        self.max_text_chars = max_text_chars
        self.sleep = sleep
        self.retry_delay = retry_delay
        # Set to False by the run when the model could not be loaded: then e-invoices are
        # booked with their original item text, and no other AI request is sent.
        self.model_available = True

    def ai_need(self, path: Path) -> str | None:
        """How will this file use the AI model? (Cheap check, used for the warm-up.)
        "full": the model reads the invoice; "item": e-invoice, the model only summarizes the
        line items in English; None: the model is not used (or the file cannot be read)."""
        suffix = path.suffix.lower()
        if suffix in (".png", ".jpg", ".jpeg"):
            return "full"
        try:
            if suffix == ".xml":
                data = path.read_bytes()
                parse_einvoice_xml(data)
                return "item" if line_item_names(data) else None
            if suffix != ".pdf":
                return None
            import pymupdf

            with pymupdf.open(path) as doc:
                if doc.needs_pass or doc.page_count == 0:
                    return None
                xml = embedded_xml_from_pdf(doc)
            if xml is None or _missing_required(parse_einvoice_xml(xml)):
                return "full"
            return "item" if line_item_names(xml) else None
        except Exception:
            return None  # unreadable: it will fail without the model

    def needs_ai(self, path: Path) -> bool:
        return self.ai_need(path) is not None

    def warm_up(self) -> None:
        """Load the model before the first invoice: one short chat request with a test image.
        Retries WARM_UP_RETRIES times, RETRY_DELAY_SECONDS apart; raises ModelUnavailable."""
        if self.model is None:
            raise ModelUnavailable("no AI model configured")
        attempts = 1 + WARM_UP_RETRIES
        last = ""
        for attempt in range(1, attempts + 1):
            start = time.monotonic()
            try:
                self.model.warm_up()
                log.info("AI model loaded (%.0f s).", time.monotonic() - start)
                return
            except Exception as exc:
                last = model_error_text(exc) or f"{type(exc).__name__}: {str(exc)[:300]}"
                log.warning("Loading the AI model failed (attempt %d of %d): %s", attempt, attempts, last)
                if attempt < attempts:
                    self.sleep(self.retry_delay)
        raise ModelUnavailable(f"the AI model could not be loaded ({last})")

    def extract(self, path: Path) -> ExtractionResult:
        suffix = path.suffix.lower()
        if suffix not in SUPPORTED_SUFFIXES:
            raise ExtractionError(f"unsupported file type '{path.suffix}'")
        if suffix == ".xml":
            data = path.read_bytes()
            try:
                raw = parse_einvoice_xml(data)
            except EInvoiceError as exc:
                raise ExtractionError(str(exc)) from exc
            return self._english_item(path.name, data, raw)
        if not self.model_available and self.ai_need(path) == "full":
            raise ModelUnavailable("the AI model is not available")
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
        for attempt in (1, 2):
            try:
                return self.model.extract(text, images)
            except ExtractionError:
                raise
            except Exception as exc:
                problem = model_error_text(exc)
                if problem is None:
                    raise ExtractionError(f"AI model call failed ({type(exc).__name__})") from exc
                log.warning("%s: AI model call failed (attempt %d of 2): %s", name, attempt, problem)
                if attempt == 2:
                    raise ModelUnavailable(f"AI model call failed twice ({problem})") from exc
                self.sleep(self.retry_delay)
        raise AssertionError("unreachable")  # pragma: no cover

    def _english_item(self, name: str, xml: bytes, raw: ExtractedInvoice) -> ExtractionResult:
        """E-invoice: all values come from the XML. Only the item text is replaced by an English
        summary of the line item names (one text-only request). If that is not possible, keep
        the original item text from the XML and add a warning."""
        names = line_item_names(xml)
        if not names:
            return ExtractionResult(raw, "e-invoice")
        if self.model is not None and self.model_available:
            item_text = "\n".join(f"- {n[:100]}" for n in names[:MAX_ITEM_NAMES])
            if len(names) > MAX_ITEM_NAMES:
                item_text += f"\n- ... and {len(names) - MAX_ITEM_NAMES} more"
            try:
                summary = " ".join(str(self.model.summarize_items(item_text)).split())
                if summary:
                    return ExtractionResult(raw.model_copy(update={"item": summary}), "e-invoice")
                log.warning("%s: item summary request returned no text.", name)
            except Exception as exc:
                problem = model_error_text(exc) or type(exc).__name__
                log.warning("%s: item summary request failed: %s", name, problem)
        return ExtractionResult(raw, "e-invoice", warnings=[ITEM_NOT_TRANSLATED])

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
            complete = xml_raw is not None and not _missing_required(xml_raw)
            if not complete:
                text = "\n\n".join(page.get_text() for page in doc).strip()
                has_text = len(text) >= MIN_TEXT_LAYER_CHARS
                if has_text:
                    # Text plus page images: the first page shows who issued the invoice,
                    # the last page usually holds the totals.
                    pages = [0] if doc.page_count == 1 else [0, doc.page_count - 1]
                else:
                    pages = self._pages_to_render(doc.page_count)
                images = [doc[i].get_pixmap(dpi=self.dpi).tobytes("png") for i in pages]

        if complete:
            return self._english_item(path.name, xml, xml_raw)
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

    def __init__(self, *, endpoint: str, model: str, num_ctx: int, timeout: float, keep_alive: str = "10m"):
        import ollama

        self._client = ollama.Client(host=endpoint, timeout=timeout)
        self.model = model
        self.num_ctx = num_ctx
        self.keep_alive = keep_alive

    def _options(self) -> dict:
        # Same options for warm-up and invoices; a different num_ctx would make Ollama reload the model.
        return {"temperature": 0, "num_ctx": self.num_ctx}

    def warm_up(self) -> None:
        """Short chat request with a small generated image, so the model (incl. vision part) is loaded."""
        import pymupdf

        pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 64, 64), False)
        pix.clear_with(255)
        self._client.chat(
            model=self.model,
            messages=[{"role": "user", "content": "This is a test image. Reply with OK.", "images": [pix.tobytes("png")]}],
            think=False,
            options=self._options(),
            keep_alive=self.keep_alive,
        )

    def summarize_items(self, item_text: str) -> str:
        """Text-only request (same model and options, so the model is not reloaded)."""
        response = self._client.chat(
            model=self.model,
            messages=[{"role": "user", "content": ITEM_PROMPT + item_text}],
            format=ItemSummary.model_json_schema(),
            think=False,
            options=self._options(),
            keep_alive=self.keep_alive,
        )
        return ItemSummary.model_validate_json(response.message.content).item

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
            options=self._options(),
            keep_alive=self.keep_alive,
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
