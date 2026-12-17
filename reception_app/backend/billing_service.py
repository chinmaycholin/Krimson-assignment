"""Billing adapter reusing clean_and_validate and generate_bill from root bill.py."""

from __future__ import annotations

from datetime import timedelta
import sys
from pathlib import Path
from typing import Any

# Ensure root Krimson/bill.py is importable regardless of launch directory
ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import bill  # noqa: E402


class StayValidationError(ValueError):
    """Raised when stay fields fail bill.py validation rules."""


def _to_raw_field(value: Any, blank_if_none: bool = True) -> str:
    """Convert JSON field values safely for bill.clean_and_validate without bool coercion."""
    if value is None:
        return "" if blank_if_none else "None"
    if isinstance(value, bool):
        return "__invalid_bool__"
    return str(value)


def _build_raw_row(payload: dict[str, Any], check_out_override: str | None = None) -> dict[str, str]:
    check_out_val = check_out_override if check_out_override is not None else _to_raw_field(payload.get("check_out"))
    return {
        "booking_id": _to_raw_field(payload.get("booking_id")),
        "property": _to_raw_field(payload.get("property")),
        "guest": _to_raw_field(payload.get("guest")),
        "room_type": _to_raw_field(payload.get("room_type")),
        "check_in": _to_raw_field(payload.get("check_in")),
        "check_out": check_out_val,
        "rate_paise": _to_raw_field(payload.get("rate_paise")),
        "discount_pct": _to_raw_field(payload.get("discount_pct", 0)),
        "extras_paise": _to_raw_field(payload.get("extras_paise", 0)),
    }


def validate_checkin(payload: dict[str, Any], seen_ids: set[str] | None = None) -> dict:
    """Validate check-in fields via bill.py; allows blank check_out for open-ended check-ins."""
    raw_check_out = _to_raw_field(payload.get("check_out")).strip()
    if raw_check_out == "":
        check_in_date = bill.parse_date(_to_raw_field(payload.get("check_in")))
        if check_in_date is None:
            raise StayValidationError("invalid date (expected real YYYY-MM-DD)")
        sentinel_out = (check_in_date + timedelta(days=1)).isoformat()
        row = _build_raw_row(payload, check_out_override=sentinel_out)
        cleaned, reason = bill.clean_and_validate(row, seen_ids or set())
        if reason is not None or cleaned is None:
            raise StayValidationError(reason or "invalid stay data")
        cleaned["check_out"] = None
        cleaned["nights"] = None
        return cleaned

    row = _build_raw_row(payload)
    cleaned, reason = bill.clean_and_validate(row, seen_ids or set())
    if reason is not None or cleaned is None:
        raise StayValidationError(reason or "invalid stay data")
    return cleaned


def compute_stay_bill(payload: dict[str, Any], seen_ids: set[str] | None = None) -> tuple[dict, dict]:
    """Validate one stay and compute its bill using root bill.py integer-paise functions."""
    row = _build_raw_row(payload)

    cleaned, reason = bill.clean_and_validate(row, seen_ids or set())
    if reason is not None or cleaned is None:
        raise StayValidationError(reason or "invalid stay data")

    computed_bill = bill.generate_bill(cleaned)
    return cleaned, computed_bill
