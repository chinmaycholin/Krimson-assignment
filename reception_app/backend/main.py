"""FastAPI application for Krimson Reception Desk & Billing API."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import billing_service, db
from .schemas import (
    BillRequest,
    BillResponse,
    CheckInRequest,
    CheckOutRequest,
    PreviewRequest,
    StayRecord,
    StaysListResponse,
)

APP_DIR = Path(__file__).resolve().parents[1]
FRONTEND_DIR = APP_DIR / "frontend"


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db(seed=True)
    yield


app = FastAPI(
    title="Krimson Reception & Billing API",
    description="Check-in, guest lookup, checkout settlement, and POST /bill powered by bill.py.",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/bill", response_model=BillResponse)
def calculate_single_bill(payload: BillRequest) -> BillResponse:
    """Optional TASK.md endpoint: take one stay as JSON and return its bill using bill.py."""
    try:
        _, computed_bill = billing_service.compute_stay_bill(payload.model_dump())
    except billing_service.StayValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return BillResponse(**computed_bill)


@app.post("/api/stays/preview", response_model=BillResponse)
def preview_bill(payload: PreviewRequest) -> BillResponse:
    """Compute a live unpersisted bill breakdown for the check-in and checkout forms."""
    try:
        _, computed_bill = billing_service.compute_stay_bill(payload.model_dump())
    except billing_service.StayValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return BillResponse(**computed_bill)


@app.get("/api/stays", response_model=StaysListResponse)
def get_stays(
    q: str = Query(default="", description="Search by guest name or booking ID"),
    status: str = Query(default="all", pattern="^(all|checked_in|checked_out)$"),
    property: str = Query(default="all", description="Filter by property code"),
) -> StaysListResponse:
    return StaysListResponse(**db.list_stays(q=q, status=status, prop=property))


@app.post("/api/checkins", response_model=StayRecord, status_code=201)
def create_checkin(payload: CheckInRequest) -> StayRecord:
    booking_id = payload.booking_id.strip()
    if not booking_id:
        raise HTTPException(status_code=422, detail="missing booking_id")
    if not payload.guest.strip():
        raise HTTPException(status_code=422, detail="guest name is required")
    if not payload.property.strip():
        raise HTTPException(status_code=422, detail="property code is required")
    if db.booking_exists(booking_id):
        raise HTTPException(status_code=409, detail="duplicate booking_id")

    try:
        cleaned = billing_service.validate_checkin(payload.model_dump())
    except billing_service.StayValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    stay = db.create_checkin(cleaned, room_type=payload.room_type)
    return StayRecord(**stay)


@app.post("/api/stays/{booking_id}/checkout", response_model=StayRecord)
def checkout_stay(booking_id: str, payload: CheckOutRequest) -> StayRecord:
    existing = db.get_stay(booking_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="booking_id not found")
    if existing["status"] == "checked_out":
        raise HTTPException(status_code=409, detail="stay is already checked out")

    final_check_out = payload.check_out if payload.check_out is not None else existing["check_out"]
    if not final_check_out or not str(final_check_out).strip():
        raise HTTPException(status_code=422, detail="check_out date is required at checkout")

    merged = {
        "booking_id": existing["booking_id"],
        "property": existing["property"],
        "guest": existing["guest"],
        "room_type": existing["room_type"],
        "check_in": existing["check_in"],
        "check_out": final_check_out,
        "rate_paise": existing["rate_paise"],
        "discount_pct": payload.discount_pct if payload.discount_pct is not None else existing["discount_pct"],
        "extras_paise": payload.extras_paise if payload.extras_paise is not None else existing["extras_paise"],
    }

    try:
        cleaned, computed_bill = billing_service.compute_stay_bill(merged)
    except billing_service.StayValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    updated = db.complete_checkout(existing["booking_id"], cleaned, computed_bill)
    return StayRecord(**updated)


@app.get("/api/stays/{booking_id}/bill", response_model=StayRecord)
def get_stay_bill(booking_id: str) -> StayRecord:
    stay = db.get_stay(booking_id)
    if stay is None:
        raise HTTPException(status_code=404, detail="booking_id not found")
    if stay["status"] != "checked_out" or stay["bill"] is None:
        raise HTTPException(status_code=409, detail="stay has not checked out yet")
    return StayRecord(**stay)


if FRONTEND_DIR.exists():
    assets_dir = FRONTEND_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/")
    def serve_index() -> FileResponse:
        return FileResponse(FRONTEND_DIR / "index.html")

    @app.get("/styles.css")
    def serve_css() -> FileResponse:
        return FileResponse(FRONTEND_DIR / "styles.css")

    @app.get("/app.js")
    def serve_js() -> FileResponse:
        return FileResponse(FRONTEND_DIR / "app.js")

    @app.get("/favicon.ico")
    def serve_favicon() -> FileResponse:
        return FileResponse(FRONTEND_DIR / "assets" / "krimson-logo.png")
