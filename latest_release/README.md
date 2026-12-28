# processInvoice

Reads invoices from `invoiceIN` with a local AI model (Ollama) and books them in `invoiceList.xlsx`.
Everything runs locally; no cloud services are used.

## Setup on Windows (once)

Copy the **contents of `latest_release`** to the Windows machine, for example to
`D:\AI_local\processInvoice` (the program folder, separate from the data folder
`D:\AI_local\readInvoice`). For an update, copy the files again; keep your own `config.toml`
if you changed it, and compare it with the new one. Never copy a workbook over the live
`invoiceList.xlsx`.

In `cmd`:

```cmd
cd /d D:\AI_local\processInvoice
py -3.14 -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
```

Check `config.toml` (base folder, model name, endpoint). Then test the system; this changes nothing:

```cmd
python process_invoices.py --check
```

## Daily use

```cmd
cd /d D:\AI_local\processInvoice
.venv\Scripts\activate
python process_invoices.py --dry-run
python process_invoices.py
```

- `--dry-run` reads all invoices and shows what would happen, but changes no file and no workbook.
- A normal run books invoices of known suppliers and moves them to `invoiceOUT`.
- New suppliers are added to the sheets `paymentMethods` and `bookingCodes` with empty values. Fill in
  Payment Method and Booking Code in Excel, save, **close Excel**, and run again.
- Excel must be closed during a normal run; otherwise the run stops with a message.
- Each run ends with a summary: processed, waiting for supplier data, duplicates, failed.
  Duplicates and failed invoices stay in `invoiceIN` and are reported on every run until you remove them.

Files created by the program in the data folder:

```
D:\AI_local\readInvoice\
  backup\   invoiceList_YYYY-MM-DD_HH-MM-SS.xlsx, one per run that changes the workbook (last 30 kept)
  logs\     run_YYYY-MM-DD_HH-MM-SS.log, one per normal run (last 30 kept)
```

Other options: `--config FILE` uses another config file, `--version` shows the version.

## Development (Linux VM)

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

Tests use synthetic data and a fake model only. Release notes: `HISTORY.md`.
