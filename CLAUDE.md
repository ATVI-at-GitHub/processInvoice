# Local invoice workflow: project context

A Python script reads invoices with a local AI model and adds them to `invoiceList.xlsx`.

- `process.txt` is the specification and has priority. This file explains the environment, the workbook and the assumptions.
- Points marked **DEFAULT** are not in `process.txt`. Use them, but keep them easy to change. Ask Peter before inventing other business rules.
- Last updated 2026-12-28 (version 0.10.0).

## Session start (Git)
1. Run `git status`. If there are uncommitted changes (e.g. from a session where the user chose "do not commit"), report them and ask how to proceed before any other git action.
2. Offer to import the current `main` and the tags from the host and wait for the user's confirmation. Never import without it:
   `flatpak-spawn --host /home/peter/bin/bundle-sync.sh processInvoice from-host`
   If the import fails, stop and report the error; do not try to fix it.
3. Before changing any file for a new task, create a branch `agent/<short-task-name>` from `main`. Continue an existing `agent/*` branch only for unfinished work on the same task.

## End of every task that changes files
Ask the user to choose one option and wait for the answer. Never commit or export without this choice.
- a) **Do not commit** – leave the changes uncommitted in the working tree.
- b) **Commit, no export** – commit all changes on the `agent/*` branch with a short, descriptive message.
- c) **Commit and export** – commit as in b), then run
  `flatpak-spawn --host /home/peter/bin/bundle-sync.sh processInvoice to-host`
  and report the branch name and the exported commits. Also suggest the tag name `vX.Y.Z` (the program version, as in `HISTORY.md`) for the user to create on the host after merging.

## Versions and release notes
- Use semantic versioning `MAJOR.MINOR.PATCH` (**DEFAULT**): PATCH for bug fixes and small changes, MINOR for new features or changed behaviour that keeps the workbook and config compatible, MAJOR for changes that need Peter to adapt the workbook, config or folders. `1.0.0` is the first version Peter accepts for real use on Windows. Peter tagged the first merged state `v0.9.0`.
- **Every commit gets a new version (Peter's rule):** raise at least PATCH. Write the new number into `HISTORY.md` and into every file changed by that commit; files not changed keep the version in which they were last changed. The program version is `__version__` in `invoiceflow/__init__.py`; raise it with every commit, even if that file has no other change. `--version` and every log show it.
- Version lines: Python files `__version__ = "X.Y.Z"`; `.cmd` files `REM processInvoice <name> - version X.Y.Z`. A test checks that the program version is the newest `HISTORY.md` entry and that no file carries a newer one.
- `HISTORY.md` holds the release notes, newest version first. Each version gets a heading `## vX.Y.Z – YYYY-MM-DD` and short entries for Peter, grouped as Added, Changed, Fixed (**DEFAULT**). Do not mention invoice contents or other personal data.
- When exporting (option c), suggest the tag `vX.Y.Z` with the program version for Peter to create on the host after merging.

## Git
- **Setup:** this VM repository has no network remote. Its only remote, `host`, points to the bundle file from the Windows host. The private GitHub remote exists only on the host, where the user reviews, merges and pushes. Branch `main` belongs to the host; in this VM it only moves through the import.
- **Commits** in this VM are authored as "Claude Code (agent)" (repository config; do not change it).
- **Branches:** commit only on `agent/*` branches, never on `main`. Never rebase, amend or force-update commits that were already exported.
- **Tags** are created by the user on the host and arrive with the import. They are read-only here: never create, move or delete tags in this VM.
- **Never** add remotes, create bundles other than with `bundle-sync.sh`, edit `bundle-sync.sh`, or write anything else into `~/VMs_shared_Folder`.
- **Confidential data:** real invoices and other personal data must never be committed. Keep them in folders listed in `.gitignore`; if a new data folder is needed, add it to `.gitignore` first.

## Two separate machines (important)

| | Development system | Target system |
|---|---|---|
| Used for | Claude Code, writing and testing code | Running the invoice workflow |
| OS | Linux in a VM | Windows 11 Home 26H2, German |
| Ollama, model, NVIDIA GPU | Assume not available | Available |
| `D:\AI_local\readInvoice` | Does not exist | Real data location |
| Real invoices | Must not be here | Yes |

Consequences for the coding agent:

- You cannot run the real workflow. Never claim that model calls, GPU use, Windows paths or Excel locking were tested. List what Peter has to verify on Windows.
- Do not install Ollama or download models in the VM, and do not try to reach the Windows machine, unless Peter asks.
- Put the Ollama call behind a small interface and use a fake in tests. All other logic must be testable on Linux with temporary folders.
- Take the base folder from the config file `config.toml` next to the script, read with the built-in `tomllib` (**DEFAULT**). A `--config` option selects another file. Default base folder: `D:\AI_local\readInvoice`. Tests override it. Do not hard-code it elsewhere.
- Use `pathlib` and only cross-platform code. No bash scripts or Linux-only packages in the deliverable. Exception: the Windows launchers `setup.cmd` (once per version: `.venv`, packages, `--check`) `run_script.cmd` (runs the workflow, passes options on, keeps the window open) and `uninstall.cmd` (written by Peter: asks, then removes `.venv` and optionally the pip cache; touches nothing else). They are ASCII with CRLF line endings (`.gitattributes`), carry the version in their `REM` line, and are tested only on Windows by Peter.
- Write commands for Peter in Windows cmd syntax.
- Provide a `--check` option that tests the target system without changing anything: folders, workbook and sheets, workbook not locked, Ollama reachable, model installed.
- Provide a `--dry-run` option that extracts and reports, but changes no file or workbook.
- Peter copies the files to Windows by hand. `latest_release/` always holds exactly the files needed to run the tool there: `setup.cmd`, `run_script.cmd`, `uninstall.cmd`, `process_invoices.py`, `config.toml`, `requirements.txt`, `README.md`, `HISTORY.md` and `invoiceflow/*.py` (no tests, no workbook). After every change to these files, and for every new version, run `.venv/bin/python tools/make_release.py` and commit the result; a test fails if the folder is out of date. Never edit files in `latest_release/` directly. Never overwrite the live `invoiceList.xlsx` with a copy from the VM.

## Target system

| Item | Value |
|---|---|
| GPU | NVIDIA GeForce RTX 5060 Ti, 16 GB VRAM, external box over Thunderbolt/USB4 |
| NVIDIA driver | 621.47 |
| Python | 3.14.7 |
| AI runtime | Ollama, native on Windows, default endpoint `http://localhost:11434` |
| Model | `gemma4:12b` (text and images), confirmed fully on the GPU |

Not confirmed: Ollama version, laptop RAM, whether the Python packages are installed, extraction accuracy on real invoices.

Packages: `ollama`, `pydantic`, `openpyxl` (`requirements.txt`) and `pymupdf` (`requirements-pymupdf.txt`). `TOOLS.md` lists every tool and package (including indirect dependencies, with versions); update it whenever `requirements.txt` or the required external tools change. All packages, including indirect ones, are pinned to exact versions with SHA-256 hashes for Windows and Linux wheels and installed with `--require-hashes --only-binary=:all:`. Only use versions uploaded at least 14 days before pinning (`pip --uploaded-prior-to`). PyMuPDF is in `requirements-pymupdf.txt` and installed with `--no-deps`; its declared dependencies (onnxruntime, numpy, ...) are not needed. `setup.cmd` recreates `.venv` for every version; `run_script.cmd` sets `ORT_DISABLE_TELEMETRY=1`. The XML embedded in ZUGFeRD/Factur-X PDFs is read with PyMuPDF, so `factur-x` (and its dependency `lxml`) is not needed. Keep the code compatible with Python 3.14.

## Code layout

- `process_invoices.py`: entry point; `config.toml`: settings.
- `invoiceflow/`: `cli` (options, logging, `--check`), `processor` (workflow per run), `extract` (file reading, model interface, `OllamaModel`), `einvoice` (UBL/CII XML), `models` (extracted data and plausibility checks), `parsing` (amounts, dates, currency), `suppliers` (matching), `workbook` (Excel access, backup), `files` (safe move, hashes, suffixes).
- `tests/`: pytest with synthetic data and fake models; run `.venv/bin/python -m pytest`.

Plausibility rules chosen in the code (**DEFAULT**, settings in `config.toml` where noted):
- Net and VAT are optional (confirmed by Peter): if both are read, net + VAT must equal gross within `amount_tolerance`; if not, warn and continue (`require_net_and_vat = false`).
- An invoice date in the future, or older than `max_invoice_age_years`, is implausible. A gross total of zero is implausible.
- Ambiguous values lead to a warning, not a failure (Peter's decision). Reading used: `1.234` / `1,234` (one separator, three digits after it) as 1234, unless only the other reading makes net + VAT = gross; slash dates like `05/06/2026` day first, unless only month first gives a plausible date. The warning names the file, the printed value and the reading used.
- Similar supplier names: one name starts with all words of the other, or a text similarity of at least 0.8.
- Credit notes: AI flag `is_credit_note`, or e-invoice type codes 381, 261, 396, 532, or UBL `CreditNote`; amounts are booked negative.

## Files on the target system

```
D:\AI_local\readInvoice\
  invoiceIN\          invoices to be processed
  invoiceOUT\         processed invoices
  invoiceList.xlsx    result workbook
  backup\             workbook backups (created by the script)
  logs\               run logs (created by the script)
```

## Workbook: invoiceList.xlsx

Three sheets, headers in row 1, currently no data rows, formulas or Excel tables.

`paymentMethods` column B (B2:B1048576) has a dropdown list (data validation, stop on other values) with the allowed Payment Methods; the input message explains them. openpyxl keeps this list when saving (a test checks it).

| Payment Method | Meaning |
|---|---|
| `credit card` | paid by company card |
| `reimbursement` | paid by employee |
| `bank transfer` | paid by invoice through NBK |
| `refund` | item has been returned |

| Sheet | Columns, in order |
|---|---|
| `overviewInvoices` | File Name, Date, Supplier, Item, Invoice Number, Amount, Currency, Payment Method, Booking Code |
| `paymentMethods` | Supplier, Payment Method |
| `bookingCodes` | Supplier, Booking Code |

- Do not rename headers, and do not add, remove or reorder columns or sheets unless Peter asks. Peter changed the column order of `overviewInvoices` on 2026-12-28 (old: Date, Item, Supplier, Amount, Currency, Payment Method, Booking Code, Invoice Number, File Name). The order is defined only in `HEADERS` in `workbook.py`; all code finds columns by header name (`COL`). A workbook with other headers or another order stops the run.
- Amount is a real number with the format `#,##0.00\ _€`. Date is a real date with the format `DD.MM.YYYY`.
- Write Booking Code exactly as entered, and Invoice Number as text (format `@`). Preserve leading zeros.
- Store every value that comes from an invoice or a file name (Item, Supplier, Currency, Invoice Number, File Name, supplier names in the supplier sheets) as plain text, never as a formula: `set_text()` in `workbook.py` sets the cell's data type to `s`. Payment Method and Booking Code are copied as entered.
- Set these formats on every new cell. Amount (column F) has no column format (only header F1 has the Amount format), Date (column B) has none, and openpyxl does not apply the existing Text style of Invoice Number (column E) to new cells.

Meaning of the columns:

- **Date:** invoice date
- **Item:** short English summary (max. 6 words) of what the whole invoice is for, translated if needed; one row per invoice, not per line item. Only Item is summarized and translated; all other values stay exactly as printed.
- **Supplier:** name as stored in the supplier sheets
- **Amount:** gross total including VAT
- **Currency:** ISO code, for example EUR
- **Payment Method, Booking Code:** looked up in the supplier sheets, never determined by the AI model
- **Invoice Number:** as printed on the invoice. If there is none, generate one (see below), warn, and process the invoice normally (**DEFAULT**)
- **File Name:** final name of the file in `invoiceOUT`, including any suffix

## Workflow

For every invoice in `invoiceIN`, on each run:

1. Extract date, item, supplier, amount, currency and invoice number.
2. Look up the supplier in `paymentMethods` and in `bookingCodes`.
3. **Both values known:** add one row to `overviewInvoices`, then move the file to `invoiceOUT`.
4. **One or both values missing:**
   - Add the supplier to each sheet where it is not listed yet, leaving the value cell empty.
   - Warn separately for a missing Payment Method and a missing Booking Code, naming supplier and file.
   - Leave the invoice in `invoiceIN` and add nothing to `overviewInvoices`.
5. Peter fills in the missing values. The next run then processes the waiting invoices.

Rules that follow from this:

- A supplier that is listed with an empty value still counts as unknown. Warn again, but do not add a second row.
- Several invoices from the same new supplier create only one row per sheet.
- Payment Method and Booking Code are both required.
- Move files safely: copy, verify, then remove from `invoiceIN`.
- Never overwrite a file in `invoiceOUT`. Add a suffix if the name exists.

Supplier matching:

- Compare names ignoring case and repeated spaces.
- If a name is only similar to a known supplier (`Muster GmbH` and `Muster GmbH & Co. KG`), do not match automatically. Treat it as new and mention the similar name in the warning.

Failures:

- If a required value is missing, unreadable or implausible, leave the invoice in `invoiceIN`, add no row, and warn. Never guess. Exception: ambiguous values (see the plausibility rules under Code layout) are read with a warning.
- If the supplier name itself is unreadable, do not add it to the supplier sheets.
- One failing invoice must not stop the others.
- End each run with a summary: processed, waiting for supplier data, duplicates, failed (duplicates count confirmed by Peter).

Invoices without a number (**DEFAULT**):

- Generate `<Supplier>-<YYYY-MM-DD>-<counter>`, for example `Muster GmbH-2026-12-31-1`. Supplier is the name as stored in the supplier sheets, the date is the invoice date.
- The counter always appears and starts at 1. Use the highest existing counter for this supplier and date in `overviewInvoices` plus 1.
- Warn, naming the file and the generated number, so Peter can check it. Then process the invoice like any other, including the duplicate check and the move.
- A generated number is only assigned when the row is booked. Waiting or failed invoices get no number yet.

Duplicates (**DEFAULT**):

- An invoice is a duplicate if its supplier and invoice number are already in `overviewInvoices`, or if an identical file (same hash) is already in `invoiceOUT`.
- For a duplicate, warn, add no row, and leave the file in `invoiceIN`. The warning repeats on every run until Peter removes the file.
- Failed invoices also stay in `invoiceIN` and are warned about on every run (as `process.txt` requires).

## Writing safely

- Before a run changes anything, check that the workbook can be written. If it is open in Excel, stop with a clear message.
- Back up the workbook once per run, right before its first change, to `backup\invoiceList_YYYY-MM-DD_HH-MM-SS.xlsx`. Keep the last 30 backups and delete older ones (**DEFAULT**, folder and number in the config). No backup for runs that change nothing, `--dry-run` or `--check`.
- Save to a temporary file, then replace the original.
- Order per invoice: decide the final file name, save the row, then move the file.
- If a run was interrupted unexpectedly (crash, power loss, window closed) after saving, the row exists but the file it names is missing from `invoiceOUT`. The next run must then finish the move, not report a duplicate or add a second row. Recognise the row:
  - with a printed invoice number: same supplier and invoice number;
  - with a generated number (**DEFAULT**): before assigning a new counter, look for a row with the same supplier and date whose File Name is missing from `invoiceOUT`, and whose File Name without suffix equals the file's name and whose amount matches. If found, reuse that row and finish the move.

## Reading invoices

- Support PDF, PNG, JPG and XML. Report other file types and leave them in place.
- E-invoices: read ZUGFeRD/Factur-X XML embedded in PDFs, and XRechnung XML (UBL and CII), directly without AI. Only for Item, the line item names go to the model in a short text-only request (same model, `num_ctx`, options) for the English summary. If that request fails or the model is not available, book the e-invoice anyway with the original XML text (first name, "(+N more)") and the warning "item text not translated, please check". These failures are not retried and do not count towards "two in a row".
- If an e-invoice PDF's XML is incomplete and the model reads the PDF, the XML values win except Item, which comes from the model (English).
- PDFs with a text layer: give the extracted text to the model, plus the page image where layout matters.
- Scans and photos: render at about 200 dpi and send the image to the model.
- Invoices can have several pages, several VAT rates, or negative totals (credit notes). A negative amount is booked, with a warning naming file, amount and row so Peter can check it (Peter's decision).
- Expect German formats (`1.234,56`, `31.12.2026`) and sometimes English ones. Use `Decimal` for calculations.
- Also extract net and VAT to check net + VAT = gross. They are not written to the workbook.

## Calling Ollama

- Keep model name, endpoint, context size and timeout in the config, because other models may be compared later.
- Set `num_ctx` explicitly (start at 16384). The observed default of 4096 is tight for page images.
- Use `think=False`, temperature 0, and one invoice at a time. The prompt (`PROMPT`, `ITEM_PROMPT` in `extract.py`) and the `item` description in `models.py` (sent as JSON schema) must say the same about Item.
- Pass a JSON schema through `format` and validate with Pydantic. Valid JSON does not mean correct values.
- The first call is slower because the model has to load.
- Warm-up (Peter's rules): before the loop, if any file needs AI (also e-invoices, for the Item summary), send one short chat request with a small generated test image, same model, `num_ctx`, `think` and options as for invoices (otherwise Ollama reloads the model). `list()` or a server ping is not enough. On failure wait 10 s and retry, up to 2 retries. If it still fails: invoices that need the model stay in `invoiceIN` untouched (listed as not handled), e-invoices are still booked with the original item text and a warning, and the run ends with exit code 2.
- During the run: on an Ollama `ResponseError`, a connection error or a timeout, wait 10 s and retry the invoice once; if it fails again, leave it in `invoiceIN` and continue. Two invoices in a row failing this way stop the run with "Ollama or the graphics card is not working properly". Other errors are not retried.
- Log status code and error message of every failed attempt, never invoice text.
- `keep_alive` (config, default `10m`) is passed on every call so the model stays loaded during the run.

```python
response = ollama.chat(
    model=cfg.model,
    messages=[{"role": "user", "content": prompt, "images": [png_bytes]}],
    format=Invoice.model_json_schema(),
    think=False,
    options={"temperature": 0, "num_ctx": 16384},
)
invoice = Invoice.model_validate_json(response.message.content)
```

## Privacy

- The finished script must run fully locally: no cloud APIs, no telemetry.
- Develop only with synthetic invoices, generated in the VM. Do not ask Peter to copy real ones there.
- Logs may contain file name, supplier and error type, but not full invoice text.
- Write one log file per run to `logs\run_YYYY-MM-DD_HH-MM-SS.log` and show the same messages on screen. Keep the last 30 log files (**DEFAULT**, folder and number in the config).

## Tests to include

New supplier; supplier listed with empty value; only one of the two values known; two invoices from the same new supplier; second run after the values were filled in; duplicate invoice; invoice without a number (generated number, counter for a second invoice from the same supplier on the same date); file name already in `invoiceOUT`; unreadable invoice; interruption between saving and moving, with a printed and with a generated number; `1.234,56` parsing; credit note; backup rotation; cell formats of a new row; program version equals the newest `HISTORY.md` entry and no file carries a newer version.
