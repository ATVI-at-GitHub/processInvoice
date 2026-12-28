# Tools and packages

Everything that is installed to run processInvoice on the Windows PC, and what is used only for
development in the Linux VM.

All Python packages are pinned to exact versions with SHA-256 hashes (`requirements.txt`,
`requirements-pymupdf.txt`, `requirements-dev.txt`). `setup.cmd` installs them with
`--require-hashes --only-binary=:all:`, so every installation gets exactly these files, and pip stops
if a file does not match its hash. Every pinned file was uploaded to PyPI at least 14 days before
pinning (resolved on 2026-12-28 with `pip --uploaded-prior-to 2026-12-14T00:00:00Z`; the newest
file is from 2026-12-10). Hashes are included for the Windows (`win_amd64`) and Linux (`x86_64`)
wheels for Python 3.14.

## 1. Installed by Peter outside Python (Windows PC)

| Tool | Version | Purpose | Installed by |
|---|---|---|---|
| Python for Windows | 3.14.7 | Runs the script | Peter (python.org installer) |
| `py` launcher | comes with Python | Lets `setup.cmd` find Python 3.14 | Python installer |
| `venv` module | part of Python | Creates the private environment `.venv` | Python (standard library) |
| `pip` | the version bundled with Python 3.14.7 | Installs the packages below into `.venv` | Python (copied into `.venv`) |
| Ollama for Windows | not confirmed | Local AI server at `http://localhost:11434` | Peter |
| Model `gemma4:12b` | — | Reads invoices (text and images) | Peter (`ollama pull gemma4:12b`) |
| NVIDIA driver | 621.47 | GPU for Ollama (RTX 5060 Ti) | Peter |
| Microsoft Excel | — | Viewing and editing `invoiceList.xlsx`; not used by the script | already installed |

**Ollama plugins:** none. The tool installs no Ollama plugins, extensions, extra models or
cloud features. It only uses the local Ollama server through the Python package `ollama` (the
official client library), and only its `chat` and `list` functions. It does not use the client's
web search or web fetch functions, which would need an Ollama cloud account.

## 2. Python packages installed by `setup.cmd` into `.venv`

`setup.cmd` deletes any old `.venv`, creates a new one and installs 15 packages into
`D:\AI_local\processInvoice\.venv` only, not into the system Python:

1. `pip install --require-hashes --only-binary=:all: -r requirements.txt`: 14 packages
   (3 requested directly, 11 needed by those).
2. `pip install --no-deps --require-hashes --only-binary=:all: -r requirements-pymupdf.txt`:
   PyMuPDF alone, **without** its dependencies.

### Requested directly

| Package | Version | Uploaded | License | Purpose in this tool |
|---|---|---|---|---|
| `ollama` | 0.6.5 | 2026-12-03 | MIT | Client for the local Ollama server |
| `pymupdf` | 2.2 | 2026-11-25 | AGPL-3.0 or Artifex commercial | Read PDFs, render pages as images, read embedded e-invoice XML (installed with `--no-deps`) |
| `pydantic` | 2.14.4 | 2026-11-19 | MIT | JSON schema for the model answer and its validation |
| `openpyxl` | 3.1.5 | 2024-06-28 | MIT | Read and write `invoiceList.xlsx` |

### Installed because the packages above need them

| Package | Version | Uploaded | License | Needed by | Purpose |
|---|---|---|---|---|---|
| `httpx` | 0.29.0 | 2026-11-26 | BSD-3-Clause | ollama | HTTP client |
| `httpcore` | 1.0.9 | 2025-04-24 | BSD-3-Clause | httpx | Low-level HTTP |
| `h11` | 0.16.0 | 2025-04-24 | MIT | httpcore | HTTP/1.1 protocol |
| `anyio` | 4.16.0 | 2026-11-01 | MIT | httpx | Networking framework |
| `idna` | 3.22 | 2026-12-10 | BSD-3-Clause | httpx, anyio | Domain names |
| `certifi` | 2026.11.20 | 2026-11-20 | MPL-2.0 | httpx, httpcore | Certificate bundle |
| `pydantic_core` | 2.50.5 | 2026-11-19 | MIT | pydantic | Validation engine (compiled; separate Windows and Linux wheels) |
| `annotated-types` | 0.8.0 | 2026-07-23 | MIT | pydantic | Type constraints |
| `typing_extensions` | 4.16.0 | 2026-07-02 | PSF-2.0 | pydantic, pydantic_core, typing-inspection | Type hints |
| `typing-inspection` | 0.4.5 | 2026-11-04 | MIT | pydantic | Type hints at runtime |
| `et_xmlfile` | 2.0.0 | 2024-10-25 | MIT | openpyxl | Writing XML inside xlsx |

### Not installed on purpose

PyMuPDF 2.x declares these dependencies, but the tool uses none of them, so `--no-deps` leaves them
out: `pymupdf4llm`, `pymupdf_layout`, `onnxruntime`, `numpy`, `networkx`, `psutil`, `PyYAML`,
`tabulate`, and through onnxruntime `flatbuffers`, `protobuf`, `packaging`. `import pymupdf` and all
tests work without them. `pip check` therefore reports them as missing; that is expected.
`run_script.cmd` also sets `ORT_DISABLE_TELEMETRY=1` as a safeguard, in case ONNX Runtime is ever
installed.

Optional extras of the installed packages (for example `pydantic[email]`, `httpx[http2]`) are not
installed.

### Python standard library modules used by the tool

No installation needed; they come with Python: `argparse`, `dataclasses`, `datetime`, `decimal`,
`difflib`, `hashlib`, `itertools`, `logging`, `os`, `pathlib`, `re`, `shutil`, `sys`, `tomllib`,
`typing`, `xml.etree.ElementTree`.

## 3. Files of the tool itself

`setup.cmd`, `run_script.cmd`, `uninstall.cmd`, `process_invoices.py`, `config.toml`, `invoiceflow\*.py`
(see `latest_release`). They download nothing and contact no server except the local Ollama.

## 4. Development only (Linux VM, not on the Windows PC)

| Tool | Version | Purpose |
|---|---|---|
| Linux VM, Python | 3.14.10 | Development and tests |
| `pytest` | 9.2.0 | Test runner (`requirements-dev.txt`, pinned with hashes) |
| `iniconfig` 2.3.1, `pluggy` 1.7.0, `Pygments` 2.21.0, `packaging` 26.4 | pinned with hashes | Needed by pytest |
| `pymupdf` and the other packages of section 2 | as in section 2 | Same packages as on Windows, Linux builds |
| Git, `bundle-sync.sh` | — | Version control and transfer to the host |
| Claude Code | — | Writing the code |
