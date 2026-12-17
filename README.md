# Hotel Stay Billing (`bill.py`)

Uses Python 3.10+ and the Python standard library only.

## How to Run

```bash
# Process stays.csv -> writes bills.json, rejects.csv, and prints property summary
python bill.py stays.csv

# Run the unit and CSV integration tests
python -m unittest -v test_bill.py

# Optional FastAPI (`POST /bill`) & Reception Desk UI (auto-opens browser)
pip install -r reception_app/requirements.txt
python reception_app/run.py
pytest -v reception_app/tests/test_api.py
```

## Assumptions

- **Rule 3 GST threshold (sub-paisa precision)**: Compares the exact unrounded discounted nightly rate (`rate_paise * (100 - discount_pct) <= 750000 * 100`) against Rs 7,500 rather than rounding the discounted rate first (e.g., `757576` at `1%` discount is `750000.24` paise, so it falls into the `18%` slab).
- **Duplicate `booking_id` after an invalid row**: IDs are trimmed before comparison and added to `seen_ids` only when a row is valid. If a first row fails validation, a later valid row with the same `booking_id` is billed.
- **Validation & formatting defaults**: Surrounding whitespace is trimmed, `extras_paise` is non-negative, blank `property`/`guest` fields are accepted (since only `booking_id` is required), and the property summary `total` sums each stay's rupee-rounded `total_paise` (including `round_off_paise`).

## Scaling to 10 Lakh (1,000,000) Rows

- **Incremental indexing for live CSV updates**: Persist a checkpoint (last read byte offset/line number) alongside an indexed `booking_id` store and running property totals so appended updates seek directly to the checkpoint and process only the delta (or compare row hashes if historical rows can change), instead of re-scanning all 10 lakh rows.
- **Move state out of RAM**: Replace in-memory `bills_by_id` and `seen_ids` with an indexed SQLite table (unique index on `booking_id`) to enforce duplicates in `O(log n)` time and fetch sorted bills in batches without exhausting RAM.
- **Stream outputs**: Write `rejects.csv` row-by-row during processing and stream `bills.json` incrementally (or use JSON Lines/NDJSON if downstream permits) instead of building one large JSON list in memory.

## AI Tool Usage

AI coding assistants (Gemini and Antigravity IDE) were used to help structure the boilerplate, write edge-case tests in `test_bill.py`, and refine this documentation. All billing rules, integer-paise math, validation logic, and test outputs were manually reviewed, understood, and verified against the worked examples.
