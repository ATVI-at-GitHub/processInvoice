"""Warm-up, retries and stopping when Ollama does not work. Fake model, synthetic images."""

from __future__ import annotations

import pymupdf
import pytest
from ollama import ResponseError

from invoiceflow.extract import Extractor, OllamaModel
from invoiceflow.processor import MODEL_DOWN_MESSAGE

from .conftest import raw

__version__ = "0.10.0"


class ScriptedModel:
    """Each call takes the next entry: an Exception is raised, anything else is returned."""

    def __init__(self, warm_up=(), extract=(), summarize=()):
        self.warm_up_script = list(warm_up)
        self.extract_script = list(extract)
        self.summarize_script = list(summarize)
        self.warm_up_calls = 0
        self.extract_calls = 0
        self.summarize_calls: list[str] = []

    def warm_up(self):
        self.warm_up_calls += 1
        result = self.warm_up_script.pop(0) if self.warm_up_script else None
        if isinstance(result, Exception):
            raise result

    def summarize_items(self, item_text):
        self.summarize_calls.append(item_text)
        result = self.summarize_script.pop(0) if self.summarize_script else "Office supplies and books"
        if isinstance(result, Exception):
            raise result
        return result

    def extract(self, text, images):
        self.extract_calls += 1
        result = self.extract_script.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def add_image(env, name: str, shade: int):
    """A synthetic 'scanned' invoice: a plain image, different content per file."""
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 200, 200), False)
    pix.clear_with(shade)
    pix.save(str(env.inp / name))


def setup(env, model):
    env.set_supplier("Muster GmbH", payment="credit card", booking="4400")
    sleeps: list[float] = []
    env.extractor = Extractor(model, dpi=50, max_page_images=3, max_text_chars=5000, sleep=sleeps.append)
    return sleeps


def test_warm_up_fails_once_then_works(env, caplog):
    model = ScriptedModel(warm_up=[ConnectionError("connection refused")], extract=[raw()])
    sleeps = setup(env, model)
    add_image(env, "a.png", 200)
    s = env.run()
    assert model.warm_up_calls == 2 and sleeps == [10]
    assert s.processed == ["a.png"] and s.aborted is None
    assert "Loading the AI model failed (attempt 1 of 3): ConnectionError: connection refused" in caplog.text


def test_warm_up_always_fails_changes_nothing(env, caplog):
    model = ScriptedModel(warm_up=[ResponseError("out of memory", 500)] * 3)
    sleeps = setup(env, model)
    add_image(env, "a.png", 200)
    add_image(env, "b.png", 100)
    before = env.workbook.read_bytes()
    s = env.run()
    assert model.warm_up_calls == 3 and sleeps == [10, 10]
    assert model.extract_calls == 0
    assert s.model_down.startswith(MODEL_DOWN_MESSAGE) and s.aborted is None
    assert s.not_handled == ["a.png", "b.png"] and s.processed == [] and s.failed == []
    assert (env.inp / "a.png").exists() and (env.inp / "b.png").exists()
    assert env.workbook.read_bytes() == before
    assert not (env.base / "backup").exists()
    assert "attempt 3 of 3): status 500: out of memory" in caplog.text


def test_invoice_fails_once_then_works(env, caplog):
    model = ScriptedModel(extract=[ResponseError("model runner has unexpectedly stopped", 500), raw()])
    sleeps = setup(env, model)
    add_image(env, "a.png", 200)
    s = env.run()
    assert s.processed == ["a.png"]
    assert model.extract_calls == 2 and sleeps == [10]
    assert "a.png: AI model call failed (attempt 1 of 2): status 500: model runner has unexpectedly stopped" in caplog.text
    assert "Büromaterial" not in caplog.text.split("booked in row")[0]  # no invoice content in the error log


def test_two_invoices_in_a_row_fail_stops_run(env, caplog):
    model = ScriptedModel(extract=[TimeoutError("timed out")] * 4)
    sleeps = setup(env, model)
    for name, shade in (("a.png", 200), ("b.png", 150), ("c.png", 100)):
        add_image(env, name, shade)
    s = env.run()
    assert model.extract_calls == 4 and sleeps == [10, 10]
    assert s.failed == ["a.png", "b.png"]
    assert s.not_handled == ["c.png"]
    assert s.aborted.startswith(MODEL_DOWN_MESSAGE)
    assert all((env.inp / n).exists() for n in ("a.png", "b.png", "c.png"))
    assert env.sheet("overviewInvoices") == []
    assert "b.png: AI model call failed (attempt 2 of 2): TimeoutError: timed out" in caplog.text


def test_failures_not_in_a_row_do_not_stop_run(env):
    err = ConnectionError("reset")
    model = ScriptedModel(extract=[err, err, raw(invoice_number="2"), err, err])
    setup(env, model)
    for name, shade in (("a.png", 200), ("b.png", 150), ("c.png", 100)):
        add_image(env, name, shade)
    s = env.run()
    assert s.aborted is None
    assert s.failed == ["a.png", "c.png"] and s.processed == ["b.png"]


def test_other_model_errors_are_not_retried(env):
    model = ScriptedModel(extract=[ValueError("bad"), raw()])
    sleeps = setup(env, model)
    add_image(env, "a.png", 200)
    s = env.run()
    assert s.failed == ["a.png"] and model.extract_calls == 1 and sleeps == []


def add_einvoice(env, name: str, number: str):
    from .test_extract import CII

    xml = CII.format(type_code="380").replace("0047-2026", number).replace("Beispiel Bürobedarf GmbH", "Muster GmbH")
    (env.inp / name).write_text(xml, encoding="utf-8")


def test_warm_up_runs_when_only_einvoices_wait(env):
    model = ScriptedModel(summarize=["Paper and specialist books"])
    setup(env, model)
    add_einvoice(env, "e.xml", "E-1")
    s = env.run()
    assert model.warm_up_calls == 1 and model.extract_calls == 0
    assert s.processed == ["e.xml"]
    assert env.cells("overviewInvoices")["D2"].value == "Paper and specialist books"
    assert "Druckerpapier A4" in model.summarize_calls[0] and "Fachbuch" in model.summarize_calls[0]


def test_model_down_einvoices_still_booked_others_wait(env, caplog):
    model = ScriptedModel(warm_up=[ConnectionError("refused")] * 3)
    sleeps = setup(env, model)
    add_einvoice(env, "e.xml", "E-1")
    add_image(env, "scan.png", 120)
    s = env.run()
    assert sleeps == [10, 10]
    assert s.processed == ["e.xml"] and s.not_handled == ["scan.png"]
    assert s.model_down.startswith(MODEL_DOWN_MESSAGE)
    assert model.summarize_calls == [] and model.extract_calls == 0
    assert env.cells("overviewInvoices")["D2"].value == "Druckerpapier A4 (+1 more)"
    assert "e.xml: item text not translated, please check." in caplog.text
    assert (env.inp / "scan.png").exists() and not (env.inp / "e.xml").exists()


def test_item_summary_failure_still_books_einvoice(env, caplog):
    model = ScriptedModel(summarize=[ResponseError("model runner has unexpectedly stopped", 500)])
    setup(env, model)
    add_einvoice(env, "e.xml", "E-1")
    s = env.run()
    assert s.processed == ["e.xml"] and s.aborted is None and s.model_down is None
    assert env.cells("overviewInvoices")["D2"].value == "Druckerpapier A4 (+1 more)"
    assert "e.xml: item summary request failed: status 500: model runner has unexpectedly stopped" in caplog.text
    assert "e.xml: item text not translated, please check." in caplog.text


def test_item_summary_failures_do_not_stop_run(env):
    err = ConnectionError("reset")
    model = ScriptedModel(summarize=[err, err, err])
    setup(env, model)
    for i in range(3):
        add_einvoice(env, f"e{i}.xml", f"E-{i}")
    s = env.run()
    assert s.processed == ["e0.xml", "e1.xml", "e2.xml"] and s.aborted is None


def test_no_warm_up_when_no_file_needs_ai(env):
    model = ScriptedModel()
    setup(env, model)
    (env.inp / "x.xml").write_text("<not-an-invoice/>")
    env.run()
    assert model.warm_up_calls == 0


def test_ollama_calls_use_keep_alive_and_same_options():
    """Warm-up, invoice and item request use the same model, num_ctx, think and keep_alive."""

    class FakeClient:
        def __init__(self):
            self.calls = []

        def chat(self, **kw):
            self.calls.append(kw)
            content = '{"item": "Office supplies"}' if "Line items" in kw["messages"][0]["content"] else raw().model_dump_json()

            class R:
                class message:
                    pass
            R.message.content = content
            return R

    m = OllamaModel(endpoint="http://localhost:11434", model="gemma4:12b", num_ctx=16384, timeout=5, keep_alive="10m")
    m._client = FakeClient()
    m.warm_up()
    m.extract("text", [b"png"])
    assert m.summarize_items("- Druckerpapier A4") == "Office supplies"
    warm, inv, item = m._client.calls
    for call in (warm, inv, item):
        assert call["keep_alive"] == "10m" and call["model"] == "gemma4:12b"
        assert call["options"] == {"temperature": 0, "num_ctx": 16384} and call["think"] is False
    assert warm["messages"][0]["images"][0].startswith(b"\x89PNG")
    assert "images" not in item["messages"][0]  # text-only request
    assert item["format"]["properties"]["item"]["type"] == "string"
