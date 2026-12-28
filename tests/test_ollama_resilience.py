"""Warm-up, retries and stopping when Ollama does not work. Fake model, synthetic images."""

from __future__ import annotations

import pymupdf
import pytest
from ollama import ResponseError

from invoiceflow.extract import Extractor, OllamaModel
from invoiceflow.processor import MODEL_DOWN_MESSAGE

from .conftest import raw

__version__ = "0.1.0"


class ScriptedModel:
    """Each call takes the next entry: an Exception is raised, anything else is returned."""

    def __init__(self, warm_up=(), extract=()):
        self.warm_up_script = list(warm_up)
        self.extract_script = list(extract)
        self.warm_up_calls = 0
        self.extract_calls = 0

    def warm_up(self):
        self.warm_up_calls += 1
        result = self.warm_up_script.pop(0) if self.warm_up_script else None
        if isinstance(result, Exception):
            raise result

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
    assert s.aborted.startswith(MODEL_DOWN_MESSAGE)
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


def test_no_warm_up_when_no_file_needs_ai(env):
    model = ScriptedModel()
    setup(env, model)
    (env.inp / "x.xml").write_text("<not-an-invoice/>")
    env.run()
    assert model.warm_up_calls == 0


def test_ollama_calls_use_keep_alive_and_same_options():
    class FakeClient:
        def __init__(self):
            self.calls = []

        def chat(self, **kw):
            self.calls.append(kw)

            class R:
                class message:
                    content = raw().model_dump_json()
            return R

    m = OllamaModel(endpoint="http://localhost:11434", model="gemma4:12b", num_ctx=16384, timeout=5, keep_alive="10m")
    m._client = FakeClient()
    m.warm_up()
    m.extract("text", [b"png"])
    warm, inv = m._client.calls
    assert warm["keep_alive"] == inv["keep_alive"] == "10m"
    assert warm["model"] == inv["model"] == "gemma4:12b"
    assert warm["options"] == inv["options"] == {"temperature": 0, "num_ctx": 16384}
    assert warm["think"] is False and inv["think"] is False
    assert warm["messages"][0]["images"][0].startswith(b"\x89PNG")
