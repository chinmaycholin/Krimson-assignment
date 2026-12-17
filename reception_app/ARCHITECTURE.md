# Krimson Reception & Billing App — Architecture & Design

This application extends the core CLI billing engine (`../bill.py`) with a **FastAPI** backend and a **Receptionist Front-Desk & Printable Invoice** web frontend, including the optional `POST /bill` endpoint described in `../TASK.md`.

---

## 1. Directory Structure

```text
reception_app/
├── ARCHITECTURE.md               # System architecture, API contract, and UI design spec
├── requirements.txt              # Python dependencies (fastapi, uvicorn, httpx, pytest)
├── backend/
│   ├── __init__.py
│   ├── billing_service.py        # Direct adapter to ../bill.py (zero duplicated math)
│   ├── db.py                     # SQLite persistence (reception.db) & initial demo guests
│   ├── schemas.py                # Pydantic request/response schemas (strict integer paise)
│   └── main.py                   # FastAPI server, POST /bill, receptionist APIs, static UI mount
├── frontend/
│   ├── index.html                # Single-page reception workstation & printable tax invoice
│   ├── styles.css                # Brand palette from krimson-logo.png + @media print rules
│   ├── app.js                    # Live search, check-in, tax preview, checkout, print trigger
│   └── assets/
│       └── krimson-logo.png      # Original logo copied from ../1 (2).png
└── tests/
    └── test_api.py               # Automated API & workflow tests using FastAPI TestClient
```

---

## 2. Backend Design (`backend/`)

### 2.1 Reuse of `../bill.py` (`billing_service.py`)
All validation and billing math stays strictly in `../bill.py`:
- `clean_and_validate(row, seen_ids)` validates `booking_id`, `property` (trim + uppercase), `YYYY-MM-DD` dates, `nights >= 1`, `rate_paise >= 0`, `0 <= discount_pct <= 100`, and `extras_paise >= 0`.
- `generate_bill(cleaned)` performs exact integer-paise arithmetic with half-up rounding (`round_half_up`), Rs 7,500 GST slab check on the exact unrounded discounted nightly rate, and nearest-rupee rounding (`round_off_paise`).
- The frontend converts human rupee inputs (e.g., `"4500.50"`) into integer paise strings/numbers via exact decimal string parsing (never floating-point multiplication).

### 2.2 Persistence (`db.py` — SQLite)
Uses Python's built-in `sqlite3` (`reception.db`, configurable via `RECEPTION_DB_PATH` for isolated tests):

| Column | Type | Notes |
|---|---|---|
| `booking_id` | `TEXT PRIMARY KEY` | Unique stay ID (trimmed) |
| `property` | `TEXT NOT NULL` | Normalized uppercase property code (`BLR1`, `BLR2`, `MYS1`, ...) |
| `guest` | `TEXT NOT NULL` | Guest full name |
| `room_type` | `TEXT NOT NULL` | `Standard`, `Deluxe`, `Suite`, etc. |
| `check_in` | `TEXT NOT NULL` | `YYYY-MM-DD` |
| `check_out` | `TEXT` | Planned `YYYY-MM-DD`, or `NULL` for open-ended check-ins |
| `rate_paise` | `INTEGER NOT NULL` | Nightly rate in paise |
| `discount_pct` | `INTEGER NOT NULL` | `0..100` |
| `extras_paise` | `INTEGER NOT NULL` | Food & extras in paise (`0` at check-in, finalized at checkout) |
| `status` | `TEXT NOT NULL` | `'checked_in'` or `'checked_out'` |
| `bill_json` | `TEXT` | JSON serialized output of `bill.generate_bill()` once settled |
| `created_at` | `TEXT NOT NULL` | ISO UTC timestamp |
| `checked_out_at` | `TEXT` | ISO UTC timestamp when settled |

On first startup when the table is empty, 4 sample checked-in stays are seeded so the receptionist can immediately test searching and checking out guests, alongside creating new check-ins.

### 2.3 API Endpoints (`main.py`)

| Method & Path | Purpose | Behavior |
|---|---|---|
| `POST /bill` | **Optional TASK.md spec endpoint** | Stateless: accepts one stay JSON (`booking_id`, `property`, `guest`, `check_in`, `check_out`, `rate_paise`, optional `room_type`/`discount_pct`/`extras_paise`), runs `bill.py`, returns the exact bill JSON (`200`) or `422` on validation failure. |
| `GET /api/health` | Health check | Returns `{"status": "ok"}`. |
| `GET /api/stays` | List & search stays | Query params: `q` (matches `guest` or `booking_id`, case-insensitive), `status` (`all` \| `checked_in` \| `checked_out`), `property`. Also returns live desk counts and suggested `next_booking_id`. |
| `POST /api/checkins` | Register guest check-in | Validates stay via `bill.py` + DB duplicate check, stores row with `status = 'checked_in'`, returns `201`. |
| `POST /api/stays/preview` | Live bill preview | Computes unpersisted tax & total breakdown via `bill.py` for real-time check-in/checkout forms. |
| `POST /api/stays/{booking_id}/checkout` | Complete checkout & generate bill | Accepts final `check_out`, `discount_pct`, `extras_paise`; validates & computes final bill via `bill.py`; transitions row to `checked_out`; persists `bill_json`; returns stay + bill. |
| `GET /api/stays/{booking_id}/bill` | Fetch stored bill | Returns generated bill + stay metadata for viewing/re-printing. |
| `GET /` | Serve UI | Serves `frontend/index.html` and static assets (`/assets/krimson-logo.png`, `/styles.css`, `/app.js`). |

---

## 3. Frontend Design & UX (`frontend/`)

### 3.1 Aesthetic Direction & Brand Palette
Derived directly from `krimson-logo.png` (`KRIMSON TECHNOLOGIES`) with high-craft editorial hospitality restraint:
- **Canvas & Surfaces**: Warm alabaster canvas (`#F7F5F0`), pure white elevated cards (`#FFFFFF`), warm hairline borders (`#E5E1D8`).
- **Typography**: Clean geometric sans-serif UI with `tabular-nums` alignment on all booking IDs, dates, paise, and rupee figures.
- **Brand Crimson**: `#9B0E1A` (hover `#7D0A14`, soft tint `#FDF2F3`) for primary actions (`Check In Guest`, `Settle & Generate Bill`, `Print Invoice`).
- **Brand Steel Blue**: `#3A78B5` (soft tint `#EEF5FC`) for active `Checked In` badges and focus states.
- **Settled Emerald**: `#166534` (soft tint `#F0FDF4`) for `Checked Out` badges.

### 3.2 Receptionist Workflow
1. **Header Strip**: Displays the original `krimson-logo.png`, property quick-filter pills (`All`, `BLR1`, `BLR2`, `MYS1`), and live front-desk metrics (`Checked In`, `Checked Out`, `Total Billed`).
2. **Check-In Panel (Left)**:
   - Captures Guest Name, Booking ID (auto-suggested, editable), Property, Room Type, Discount %, Nightly Rate (entered in Rs, converted deterministically to exact paise), Check-In Date, and optional Check-Out Date (defaults to blank so receptionists can check guests in with just a check-in date).
   - Displays a real-time per-night tariff preview (or full stay estimate if an optional check-out date is entered) via `/api/stays/preview`.
   - Submits via `POST /api/checkins` and refreshes the active guest list.
3. **Search & Checkout Desk (Right)**:
   - Instant search bar (`/` shortcut) filtering by guest name or booking ID, paired with `Checked In` / `Checked Out` / `All` tabs.
   - Clicking **Check Out** opens a settlement modal where the receptionist confirms the actual check-out date, adds final Food & Extras (Rs) or Discount (%), inspects the live server-calculated breakdown, and clicks **Settle & Generate Bill**.
4. **Printable Tax Invoice (`@media print`)**:
   - Opens immediately upon checkout (or via **View / Print Bill** on any checked-out row).
   - Displays `krimson-logo.png`, guest/stay metadata, itemized room charge, room GST (`5%`/`18%`), extras, extras GST (`5%`), round-off, and grand total in rupees.
   - Clicking **Print Bill** triggers `window.print()`; `@media print` CSS hides all workspace controls and formats only the invoice cleanly for A4/Letter/PDF printing.
