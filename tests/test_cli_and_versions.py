"""CLI, config, logging and version consistency."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from invoiceflow import cli
from invoiceflow.config import ConfigError, load_config

from .conftest import REPO

__version__ = "0.1.0"

VERSION_LINE = re.compile(r'^__version__ = "(\d+\.\d+\.\d+)"$', re.MULTILINE)
HISTORY_HEADING = re.compile(r"^## (?:v(\d+\.\d+\.\d+) – \d{4}-\d{2}-\d{2}|Unreleased \(v(\d+\.\d+\.\d+)\))$", re.MULTILINE)


def source_files() -> list[Path]:
    skip = {".venv", "__pycache__", "latest_release"}  # latest_release is checked by its own test
    return sorted(p for p in REPO.rglob("*.py") if not skip & set(p.relative_to(REPO).parts))


def test_every_source_file_has_the_same_version_as_history():
    versions = {}
    for p in source_files():
        found = VERSION_LINE.findall(p.read_text(encoding="utf-8"))
        assert len(found) == 1, f"{p.relative_to(REPO)} must contain exactly one __version__ line"
        versions[str(p.relative_to(REPO))] = found[0]
    assert len(set(versions.values())) == 1, versions
    history = (REPO / "HISTORY.md").read_text(encoding="utf-8")
    first = HISTORY_HEADING.search(history)
    assert first, "HISTORY.md needs a heading '## vX.Y.Z – YYYY-MM-DD' or '## Unreleased (vX.Y.Z)'"
    assert (first[1] or first[2]) == next(iter(versions.values()))
    for cmd in ("setup.cmd", "run_script.cmd", "uninstall.cmd"):
        text = (REPO / cmd).read_bytes().decode("ascii")
        assert f"- version {first[1] or first[2]}\r\n" in text, f"{cmd} needs the current version in its REM line"
        assert "\n" not in text.replace("\r\n", ""), f"{cmd} must use CRLF line endings"


def test_version_option(capsys):
    with pytest.raises(SystemExit):
        cli.main(["--version"], default_config=REPO / "config.toml")
    assert "0.1.0" in capsys.readouterr().out


def test_shipped_config_is_valid():
    cfg = load_config(REPO / "config.toml")
    assert cfg.model == "gemma4:12b" and cfg.num_ctx == 16384
    assert str(cfg.base_folder) == r"D:\AI_local\readInvoice"


def test_config_errors(tmp_path):
    with pytest.raises(ConfigError):
        load_config(tmp_path / "missing.toml")
    bad = tmp_path / "bad.toml"
    bad.write_text("[ollama]\nnum_ctx = 'big'\n")
    with pytest.raises(ConfigError):
        load_config(bad)


def test_check_mode_changes_nothing(env, capsys, monkeypatch):
    class FakeOllama:
        def __init__(self, **kw):
            pass

        def check(self):
            return False, "Ollama not reachable (fake)"

    monkeypatch.setattr(cli, "OllamaModel", FakeOllama)
    before = sorted(p.name for p in env.base.iterdir())
    code = cli.main(["--check", "--config", str(env.config_file)])
    out = capsys.readouterr().out
    assert code == 1
    assert "[OK]    Workbook invoiceList.xlsx: sheets and headers as expected" in out
    assert "[FAIL]  Ollama not reachable (fake)" in out
    assert sorted(p.name for p in env.base.iterdir()) == before


def test_normal_run_writes_log_file_and_rotates(env, monkeypatch):
    class FakeOllama:
        def __init__(self, **kw):
            pass

    monkeypatch.setattr(cli, "OllamaModel", FakeOllama)
    logs = env.base / "logs"
    logs.mkdir()
    for i in range(35):
        (logs / f"run_2026-01-{i:02d}_00-00-00.log").write_text("old")
    assert cli.main(["--config", str(env.config_file)]) == 0
    remaining = sorted(p.name for p in logs.iterdir())
    assert len(remaining) == 30
    newest = remaining[-1]
    assert "process_invoices 0.1.0" in (logs / newest).read_text(encoding="utf-8")


def test_latest_release_folder_is_up_to_date():
    """latest_release/ must hold exactly the current runtime files (run tools/make_release.py)."""
    import sys

    sys.path.insert(0, str(REPO / "tools"))
    try:
        from make_release import RELEASE, release_files
    finally:
        sys.path.pop(0)
    expected = {rel.as_posix() for rel in release_files()}
    present = {p.relative_to(RELEASE).as_posix() for p in RELEASE.rglob("*")
               if p.is_file() and "__pycache__" not in p.parts}
    assert present == expected, "latest_release/ is out of date: run python tools/make_release.py"
    for rel in expected:
        assert (RELEASE / rel).read_bytes() == (REPO / rel).read_bytes(), f"{rel} differs: run python tools/make_release.py"
