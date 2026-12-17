"""Pydantic request/response schemas for the FastAPI reception & billing API."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


class BillRequest(BaseModel):
    """Single stay payload accepted by POST /bill (per TASK.md optional spec)."""

    booking_id: Any = ""
    property: Any = ""
    guest: Any = ""
    room_type: Any = ""
    check_in: Any = ""
    check_out: Any = ""
    rate_paise: Any = ""
    discount_pct: Any = 0
    extras_paise: Any = 0


class BillResponse(BaseModel):
    """Exact 11-field integer-paise bill output matching TASK.md."""

    booking_id: str
    property: str
    guest: str
    nights: int
    room_taxable_paise: int
    room_gst_pct: int
    room_gst_paise: int
    extras_paise: int
    extras_gst_paise: int
    round_off_paise: int
    total_paise: int


class CheckInRequest(BaseModel):
    """Receptionist check-in request payload (check_out optional until departure)."""

    booking_id: str = Field(..., min_length=1)
    property: str = Field(..., min_length=1)
    guest: str = Field(..., min_length=1)
    room_type: str = "Deluxe"
    check_in: str
    check_out: str | None = None
    rate_paise: Any
    discount_pct: Any = 0
    extras_paise: Any = 0


class PreviewRequest(BaseModel):
    """Stateless live bill preview payload for check-in / checkout calculators."""

    booking_id: str = "PREVIEW"
    property: str = "BLR1"
    guest: str = "Guest"
    room_type: str = "Deluxe"
    check_in: str
    check_out: str
    rate_paise: Any
    discount_pct: Any = 0
    extras_paise: Any = 0


class CheckOutRequest(BaseModel):
    """Settlement adjustments submitted when checking out a guest."""

    check_out: str | None = None
    discount_pct: Any | None = None
    extras_paise: Any | None = None


class StayRecord(BaseModel):
    """Full stay record returned to the receptionist UI."""

    booking_id: str
    property: str
    guest: str
    room_type: str
    check_in: str
    check_out: str | None = None
    nights: int | None = None
    rate_paise: int
    discount_pct: int
    extras_paise: int
    status: Literal["checked_in", "checked_out"]
    bill: BillResponse | None = None
    created_at: str
    checked_out_at: str | None = None


class StaysSummary(BaseModel):
    """Live front-desk summary counts and totals in integer paise."""

    checked_in_count: int
    checked_out_count: int
    total_billed_paise: int
    properties: list[str]
    next_booking_id: str


class StaysListResponse(BaseModel):
    """Search and filter response for GET /api/stays."""

    stays: list[StayRecord]
    summary: StaysSummary
