# Release notes

## v0.10.0 – 2026-12-28

### Changed
- Item is now always a short English summary (max. 6 words) of what the whole invoice is for, whatever the language of the invoice. All other values stay exactly as printed.
- E-invoices: values still come from the XML without AI; only the item text is summarized in English by the model (short text-only request). If that fails, the e-invoice is booked with the original item text and the warning "item text not translated, please check".
- The model is also loaded when only e-invoices are waiting. If it cannot be loaded, e-invoices are still booked (original item text, warning); invoices that need the model stay in `invoiceIN`.

## v0.9.1 – 2026-12-28

### Changed
- Version numbers aligned with the tag `v0.9.0`: from now on every commit raises the version (at least the last number), in `HISTORY.md` and in every file changed by that commit. `--version` shows the program version.
- Cleanup of the project notes (`CLAUDE.md`): versioning rules updated, outdated branch note removed.

## v0.9.0 – 2026-12-28

First version of the invoice workflow (tag `v0.9.0`), not yet tested on the Windows target system.
The files of this version still show the internal number 0.1.0.

### Added
- `process_invoices.py` reads all invoices in `invoiceIN` (PDF, PNG, JPG, XML) and books them in `invoiceList.xlsx`.
- E-invoices (ZUGFeRD/Factur-X PDFs, XRechnung UBL and CII) are read directly, without AI.
- Other invoices are read by the local Ollama model; amounts and dates are checked in Python (net + VAT = gross).
- Payment Method and Booking Code are taken from the supplier sheets; new suppliers are added there and their invoices wait.
- Invoices without a number get a generated number `<Supplier>-<YYYY-MM-DD>-<counter>`.
- Duplicate detection (same supplier and invoice number, or identical file in `invoiceOUT`).
- Ambiguous amounts (`1.234`) and dates (`05/06/2026`) are booked with a warning; net + VAT is used to decide the amount where possible.
- Safe writing: workbook backup per run (last 30 kept), save via temporary file, files copied and verified before removal, recovery after an interrupted run.
- Template `invoiceList.xlsx`: dropdown list for Payment Method (credit card, reimbursement, bank transfer, refund).
- `setup.cmd` (install and check, once per version) and `run_script.cmd` (run the workflow) for Windows.
- All packages pinned to exact versions with hashes; PyMuPDF installed without its unused dependencies.
- `uninstall.cmd` removes the Python environment (and optionally the pip cache).
- Values from invoices and file names are always stored as text in the workbook, never as formulas.
- Long text layers: beginning and end are sent to the model (middle part left out, with a warning); for PDFs with a text layer, the first and the last page are sent as images.
- Warning for every negative amount that is booked (credit notes), so it can be checked.
- Column order of `overviewInvoices`: File Name, Date, Supplier, Item, Invoice Number, Amount, Currency, Payment Method, Booking Code.
- The AI model is loaded (warm-up with a test image) before the first invoice; if it cannot be loaded, the run stops before changing anything.
- AI calls that fail because of Ollama, the connection or a timeout are retried once after 10 seconds; two invoices failing in a row stop the run ("Ollama or the graphics card is not working properly").
- `keep_alive = "10m"` in `config.toml` keeps the model loaded during the run.
- Options `--check`, `--dry-run`, `--config` and `--version`; one log file per run in `logs` (last 30 kept).
