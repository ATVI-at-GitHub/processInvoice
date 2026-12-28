"""Parse amounts, dates and currencies as printed on invoices (German and English)."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation

__version__ = "0.1.0"


class ParseError(ValueError):
    """A value could not be read."""


class AmbiguousValue(ParseError):
    """A value has two possible readings. `default` is the preferred one."""

    def __init__(self, message: str, default, alternative):
        super().__init__(message)
        self.default = default
        self.alternative = alternative


_CURRENCY_SYMBOLS = {"€": "EUR", "$": "USD", "£": "GBP", "CHF": "CHF", "FR.": "CHF", "SFR": "CHF"}


def parse_amount(text: str | int | float | Decimal | None) -> Decimal:
    """Parse '1.234,56', '1,234.56', '-12,50', '12,50-', '(12.50)', '€ 1.234,56'.

    Ambiguous values such as '1.234' or '1,234' (thousands separator or three
    decimals?) raise AmbiguousValue: default = thousands separator (1234), because
    invoice totals have two decimals; alternative = three decimals (1.234).
    """
    if text is None:
        raise ParseError("no amount")
    if isinstance(text, bool):
        raise ParseError("not an amount")
    if isinstance(text, Decimal):
        return text
    if isinstance(text, int):
        return Decimal(text)
    if isinstance(text, float):
        return Decimal(repr(text))

    s = text.strip()
    if not s:
        raise ParseError("no amount")
    negative = False
    if s.startswith("(") and s.endswith(")"):
        negative, s = True, s[1:-1]
    # Remove currency codes/symbols and spaces (also non-breaking and thin spaces).
    s = re.sub(r"[A-Za-z€$£\s\u00a0\u202f']", "", s)
    if s.startswith("-") or s.startswith("−"):
        negative, s = not negative, s[1:]
    elif s.startswith("+"):
        s = s[1:]
    if s.endswith("-") or s.endswith("−"):
        negative, s = not negative, s[:-1]
    if not s or not re.fullmatch(r"[0-9.,]+", s) or not re.search(r"\d", s):
        raise ParseError(f"not an amount: {text!r}")

    has_dot, has_comma = "." in s, "," in s
    if has_dot and has_comma:
        decimal_sep = "," if s.rfind(",") > s.rfind(".") else "."
        thousands_sep = "." if decimal_sep == "," else ","
        int_part, _, frac = s.rpartition(decimal_sep)
        if decimal_sep in int_part or not _valid_grouping(int_part, thousands_sep):
            raise ParseError(f"not an amount: {text!r}")
        number = int_part.replace(thousands_sep, "") + "." + frac
    elif has_dot or has_comma:
        sep = "." if has_dot else ","
        parts = s.split(sep)
        if len(parts) > 2:
            # '1.234.567' -> thousands separators only
            if not _valid_grouping(s, sep):
                raise ParseError(f"not an amount: {text!r}")
            number = s.replace(sep, "")
        else:
            int_part, frac = parts
            if len(frac) == 3 and int_part not in ("", "0") and len(int_part) <= 3:
                sign = -1 if negative else 1
                raise AmbiguousValue(
                    f"ambiguous amount {text!r} (thousands separator or three decimals)",
                    default=sign * Decimal(int_part + frac),
                    alternative=sign * Decimal(int_part + "." + frac),
                )
            number = (int_part or "0") + "." + frac
    else:
        number = s
    try:
        value = Decimal(number)
    except InvalidOperation as exc:
        raise ParseError(f"not an amount: {text!r}") from exc
    return -value if negative else value


def _valid_grouping(int_part: str, sep: str) -> bool:
    if sep not in int_part:
        return int_part.isdigit()
    groups = int_part.split(sep)
    return (
        1 <= len(groups[0]) <= 3
        and groups[0].isdigit()
        and all(len(g) == 3 and g.isdigit() for g in groups[1:])
    )


_MONTHS = {
    # German
    "januar": 1, "jänner": 1, "jan": 1, "februar": 2, "feb": 2, "märz": 3, "maerz": 3,
    "mär": 3, "mrz": 3, "april": 4, "apr": 4, "mai": 5, "juni": 6, "jun": 6, "juli": 7,
    "jul": 7, "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9, "oktober": 10,
    "okt": 10, "november": 11, "nov": 11, "dezember": 12, "dez": 12,
    # English
    "january": 1, "february": 2, "march": 3, "mar": 3, "may": 5, "june": 6, "july": 7,
    "october": 10, "oct": 10, "december": 12, "dec": 12,
}


def parse_date(text: str | date | None) -> date:
    """Parse '31.12.2026', '31.12.26', '2026-12-31', '20261231', '31. Dezember 2026',
    'December 31, 2026', '31/12/2026'. Ambiguous slash dates such as '05/06/2026'
    raise AmbiguousValue: default = day first (5 June), alternative = month first.
    """
    if text is None:
        raise ParseError("no date")
    if isinstance(text, date):
        return text
    s = text.strip()
    if not s:
        raise ParseError("no date")
    try:
        if m := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", s):
            return date(int(m[1]), int(m[2]), int(m[3]))
        if m := re.fullmatch(r"(\d{4})(\d{2})(\d{2})", s):
            return date(int(m[1]), int(m[2]), int(m[3]))
        if m := re.fullmatch(r"(\d{1,2})\.\s?(\d{1,2})\.\s?(\d{2}|\d{4})", s):
            return date(_year(m[3]), int(m[2]), int(m[1]))
        if m := re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", s):
            a, b = int(m[1]), int(m[2])
            if a > 12 >= b:
                return date(int(m[3]), b, a)
            if b > 12 >= a:
                return date(int(m[3]), a, b)
            if a == b:
                return date(int(m[3]), a, b)
            raise AmbiguousValue(
                f"ambiguous date {text!r} (day/month order unknown)",
                default=date(int(m[3]), b, a),
                alternative=date(int(m[3]), a, b),
            )
        if m := re.fullmatch(r"(\d{1,2})\.?\s+([A-Za-zÄÖÜäöü]+)\.?,?\s+(\d{4})", s):
            return date(int(m[3]), _month(m[2]), int(m[1]))
        if m := re.fullmatch(r"([A-Za-zÄÖÜäöü]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})", s):
            return date(int(m[3]), _month(m[1]), int(m[2]))
    except ParseError:
        raise
    except ValueError as exc:
        raise ParseError(f"invalid date: {text!r}") from exc
    raise ParseError(f"unknown date format: {text!r}")


def _year(y: str) -> int:
    return 2000 + int(y) if len(y) == 2 else int(y)


def _month(name: str) -> int:
    try:
        return _MONTHS[name.lower()]
    except KeyError:
        raise ParseError(f"unknown month name: {name!r}") from None


def parse_currency(text: str | None) -> str:
    """Return an ISO 4217 code such as 'EUR'. Accepts '€', 'eur', 'EUR'."""
    if text is None:
        raise ParseError("no currency")
    s = text.strip().upper()
    if s in _CURRENCY_SYMBOLS:
        return _CURRENCY_SYMBOLS[s]
    if re.fullmatch(r"[A-Z]{3}", s):
        return s
    raise ParseError(f"unknown currency: {text!r}")
