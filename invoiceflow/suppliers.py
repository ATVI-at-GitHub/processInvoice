"""Supplier matching: exact match ignoring case and repeated spaces; similar names are reported."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass

__version__ = "0.1.0"

SIMILARITY_THRESHOLD = 0.8


def normalize_name(name: str) -> str:
    return " ".join(name.split()).casefold()


def _words(key: str) -> list[str]:
    return [w for w in re.split(r"[^\w]+", key) if w]


def is_similar(a: str, b: str) -> bool:
    """True if two different normalized names look alike (e.g. 'muster gmbh' / 'muster gmbh & co. kg')."""
    if a == b:
        return False
    wa, wb = _words(a), _words(b)
    shorter, longer = (wa, wb) if len(wa) <= len(wb) else (wb, wa)
    if shorter and longer[: len(shorter)] == shorter:
        return True
    return difflib.SequenceMatcher(None, a, b).ratio() >= SIMILARITY_THRESHOLD


def _is_empty(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


@dataclass(frozen=True)
class SupplierStatus:
    name: str                       # name as stored in the supplier sheets, or as read if new
    in_payment_sheet: bool
    in_booking_sheet: bool
    payment_method: object          # None if missing
    booking_code: object            # None if missing
    booking_row: int | None
    similar: list[str]              # similar known names (only if not listed exactly)

    @property
    def complete(self) -> bool:
        return self.payment_method is not None and self.booking_code is not None


class SupplierDirectory:
    def __init__(self, payment: dict[str, tuple[str, object, int]], booking: dict[str, tuple[str, object, int]]):
        self.payment = payment
        self.booking = booking

    def lookup(self, name: str) -> SupplierStatus:
        key = normalize_name(name)
        pay = self.payment.get(key)
        book = self.booking.get(key)
        stored = pay[0] if pay else book[0] if book else " ".join(name.split())
        similar: list[str] = []
        complete = pay is not None and book is not None and not _is_empty(pay[1]) and not _is_empty(book[1])
        if not complete:
            seen = {key}
            for k, (stored_name, _, _) in list(self.payment.items()) + list(self.booking.items()):
                if k not in seen and is_similar(key, k):
                    seen.add(k)
                    similar.append(stored_name)
        return SupplierStatus(
            name=stored,
            in_payment_sheet=pay is not None,
            in_booking_sheet=book is not None,
            payment_method=None if not pay or _is_empty(pay[1]) else pay[1],
            booking_code=None if not book or _is_empty(book[1]) else book[1],
            booking_row=book[2] if book else None,
            similar=similar,
        )
