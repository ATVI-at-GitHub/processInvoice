# processInvoice

Reads invoices from `invoiceIN` with a local AI model (Ollama) and books them in `invoiceList.xlsx`.
Everything runs locally; no cloud services are used.

## Setup on Windows (once)

Copy the **contents of `latest_release`** to the Windows machine, for example to
`D:\AI_local\processInvoice` (the program folder, separate from the data folder
`D:\AI_local\readInvoice`). For an update, copy the files again; keep your own `config.toml`
if you changed it, and compare it with the new one. Never copy a workbook over the live
`invoiceList.xlsx`.

Then double-click **`setup.cmd`** in that folder. It creates the Python environment (`.venv`),
installs the packages and runs a check of folders, workbook, Ollama and model. It changes nothing
in the data folder. Run it again after copying a new version. Check `config.toml` first
(base folder, model name, endpoint).

## Daily use

Double-click **`run_script.cmd`**. It runs the whole workflow and keeps the window open at the end.
Options can be added when it is called from `cmd`:

```cmd
D:\AI_local\processInvoice\run_script.cmd --dry-run
D:\AI_local\processInvoice\run_script.cmd --config config_test.toml
D:\AI_local\processInvoice\setup.cmd --config config_test.toml
```

- `--dry-run` reads all invoices and shows what would happen, but changes no file and no workbook.
- `--config FILE` uses another config file (for example a test folder); `setup.cmd` accepts it too.
- A normal run books invoices of known suppliers and moves them to `invoiceOUT`.
- New suppliers are added to the sheets `paymentMethods` and `bookingCodes` with empty values. Fill in
  Payment Method and Booking Code in Excel, save, **close Excel**, and run again.
- Item is a short English summary of the invoice (max. 6 words). For e-invoices, if the model is not
  available, the original item text is used with the warning "item text not translated, please check".
- Negative amounts (credit notes) are booked with a warning; please check them.
- Before the first invoice that needs AI, the model is loaded. If Ollama does not answer (also after
  2 retries), the run stops before changing anything. If two invoices in a row fail because of
  Ollama, the run stops with "Ollama or the graphics card is not working properly"; restart Ollama
  (or the PC) and run again.
- Excel must be closed during a normal run; otherwise the run stops with a message.
- Each run ends with a summary: processed, waiting for supplier data, duplicates, failed.
  Duplicates and failed invoices stay in `invoiceIN` and are reported on every run until you remove them.

## Removing the Python packages

Double-click **`uninstall.cmd`** to remove all Python add-ons that `setup.cmd` installed: it deletes
the folder `.venv` (after asking) and can also clear pip's download cache. It does not touch
invoices, `invoiceList.xlsx`, `config.toml`, the scripts, Python itself, Ollama or the model.
Run `setup.cmd` to install them again.

Files created by the program in the data folder:

```
D:\AI_local\readInvoice\
  backup\   invoiceList_YYYY-MM-DD_HH-MM-SS.xlsx, one per run that changes the workbook (last 30 kept)
  logs\     run_YYYY-MM-DD_HH-MM-SS.log, one per normal run (last 30 kept)
```

`run_script.cmd --version` shows the installed version.

## Development (Linux VM)

```sh
python3 -m venv .venv
.venv/bin/python -m pip install --require-hashes --only-binary=:all: -r requirements.txt -r requirements-dev.txt
.venv/bin/python -m pip install --no-deps --require-hashes --only-binary=:all: -r requirements-pymupdf.txt
.venv/bin/python -m pytest
```

All packages are pinned with hashes; see `TOOLS.md`.

Tests use synthetic data and a fake model only. Release notes: `HISTORY.md`.
