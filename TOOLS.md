# Tools and packages

Everything that is installed to run processInvoice on the Windows PC, and what is used only for
development in the Linux VM.

Package versions were resolved on 2026-12-28 for Windows (64-bit) and Python 3.14 with
`pip install --dry-run --report … --platform win_amd64 --python-version 3.14 -r requirements.txt`.
`requirements.txt` sets only minimum versions, so `setup.cmd` installs the newest compatible
versions available on the day it runs. Later installs can therefore show newer version numbers.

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

`setup.cmd` runs `pip install -r requirements.txt`, which installs 4 packages directly and
23 more that those packages need. All 27 are installed into `D:\AI_local\processInvoice\.venv`
only, not into the system Python.

### Requested directly (`requirements.txt`)

| Package | Version | License | Purpose in this tool |
|---|---|---|---|
| `ollama` | 0.6.5 | MIT | Client for the local Ollama server |
| `pymupdf` | 2.3 | AGPL-3.0 or Artifex commercial | Read PDFs, render pages as images, read embedded e-invoice XML |
| `pydantic` | 2.14.4 | MIT | JSON schema for the model answer and its validation |
| `openpyxl` | 3.1.5 | MIT | Read and write `invoiceList.xlsx` |

### Installed because the packages above need them

| Package | Version | License | Needed by | Purpose |
|---|---|---|---|---|
| `httpx` | 0.29.0 | BSD-3-Clause | ollama | HTTP client |
| `httpcore` | 1.0.9 | BSD-3-Clause | httpx | Low-level HTTP |
| `h11` | 0.16.0 | MIT | httpcore | HTTP/1.1 protocol |
| `anyio` | 4.16.0 | MIT | httpx | Networking framework |
| `idna` | 3.22 | BSD-3-Clause | httpx, anyio | Domain names |
| `certifi` | 2026.11.20 | MPL-2.0 | httpx, httpcore | Certificate bundle |
| `pydantic_core` | 2.50.5 | MIT | pydantic | Validation engine |
| `annotated-types` | 0.9.0 | MIT | pydantic | Type constraints |
| `typing_extensions` | 4.16.0 | PSF-2.0 | pydantic, pydantic_core, typing-inspection | Type hints |
| `typing-inspection` | 0.4.5 | MIT | pydantic | Type hints at runtime |
| `et_xmlfile` | 2.0.0 | MIT | openpyxl | Writing XML inside xlsx |
| `pymupdf4llm` | 2.3 | (not stated) | pymupdf | Text export for AI tools; not used by this tool |
| `pymupdf_layout` | 2.3 | (not stated) | pymupdf | Layout analysis; not used by this tool |
| `onnxruntime` | 1.32.0 | MIT | pymupdf | Runs ML models (for layout analysis); not used by this tool |
| `numpy` | 2.5.5 | BSD-3-Clause and others | pymupdf, onnxruntime | Numeric arrays; not used directly |
| `networkx` | 3.7 | BSD-3-Clause | pymupdf | Graph library; not used directly |
| `psutil` | 7.2.2 | BSD-3-Clause | pymupdf | System information; not used directly |
| `PyYAML` | 6.0.5 | MIT | pymupdf | YAML files; not used directly |
| `tabulate` | 0.10.0 | MIT | pymupdf | Table text output; not used directly |
| `flatbuffers` | 26.12.11 | Apache-2.0 | onnxruntime | Data format |
| `protobuf` | 7.37.1 | BSD-3-Clause | onnxruntime | Data format |
| `packaging` | 26.4 | Apache-2.0 or BSD-2-Clause | onnxruntime | Version handling |

Not installed: optional extras of these packages (for example `pydantic[email]`,
`httpx[http2]`). No package needs extra Windows-only dependencies in this configuration.

### Python standard library modules used by the tool

No installation needed; they come with Python: `argparse`, `dataclasses`, `datetime`, `decimal`,
`difflib`, `hashlib`, `itertools`, `logging`, `os`, `pathlib`, `re`, `shutil`, `sys`, `tomllib`,
`typing`, `xml.etree.ElementTree`.

## 3. Files of the tool itself

`setup.cmd`, `run_script.cmd`, `process_invoices.py`, `config.toml`, `invoiceflow\*.py`
(see `latest_release`). They download nothing and contact no server except the local Ollama.

## 4. Development only (Linux VM, not on the Windows PC)

| Tool | Version | Purpose |
|---|---|---|
| Linux VM, Python | 3.14.10 | Development and tests |
| `pytest` | 9.2.0 | Test runner (`requirements-dev.txt`) |
| `iniconfig` 2.3.1, `pluggy` 1.7.0, `Pygments` 2.21.1, `packaging` 26.4 | as installed with pytest | Needed by pytest |
| `pymupdf` and the other packages of section 2 | as in section 2 | Same packages as on Windows, Linux builds |
| Git, `bundle-sync.sh` | — | Version control and transfer to the host |
| Claude Code | — | Writing the code |
