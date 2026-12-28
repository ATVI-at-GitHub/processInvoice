"""Entry point. Usage (Windows cmd):

    python process_invoices.py --check
    python process_invoices.py --dry-run
    python process_invoices.py
"""

import sys

from invoiceflow.cli import main

__version__ = "0.9.1"

if __name__ == "__main__":
    sys.exit(main())
