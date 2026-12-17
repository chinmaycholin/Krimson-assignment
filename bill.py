"""Hotel stay billing processor for the KRIMSON Technologies practical task.

Prepared for review by Darshan L.
Reads a stays CSV, calculates bills strictly in integer paise, writes
bills.json and rejects.csv, and prints a property-wise summary.
"""

from __future__ import annotations

import csv
import json
import re
import sys
from datetime import datetime

BILLS_FILE = "bills.json"
REJECTS_FILE = "rejects.csv"
GST_THRESHOLD_PAISE = 750000  # Rs 7,500 threshold for 5% vs 18% room GST
DATE_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def round_half_up(numerator: int, denominator: int) -> int:
    """Divide non-negative ints with .5 always rounding up, avoiding floats."""
    return (2 * numerator + denominator) // (2 * denominator)


def parse_whole(raw: str | None, allow_blank: bool = False) -> int | None:
    """Parse a non-negative ASCII whole number; blank returns 0 when allowed."""
    text = (raw or "").strip()
    if text == "":
        return 0 if allow_blank else None
    # Restrict to ASCII digits so characters like "²" don't pass isdigit() and crash int()
    if not (text.isascii() and text.isdigit()):
        return None
    return int(text)


def parse_date(raw: str | None):
    """Parse a real calendar date strictly in YYYY-MM-DD format."""
    text = (raw or "").strip()
    # Pre-check exact digits because strptime accepts space-padded days like "2026-11- 3"
    if not DATE_PATTERN.fullmatch(text):
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        return None


def clean_and_validate(row: dict, seen_ids: set[str]) -> tuple[dict | None, str | None]:
    """Normalize fields and enforce billing validation rules for a single row."""
    booking_id = (row.get("booking_id") or "").strip()
    if not booking_id:
        return None, "missing booking_id"
    if booking_id in seen_ids:
        return None, "duplicate booking_id"

    prop = (row.get("property") or "").strip().upper()
    guest = (row.get("guest") or "").strip()

    check_in = parse_date(row.get("check_in", ""))
    check_out = parse_date(row.get("check_out", ""))
    if check_in is None or check_out is None:
        return None, "invalid date (expected real YYYY-MM-DD)"

    nights = (check_out - check_in).days
    if nights < 1:
        return None, "check_out must be after check_in"

    rate_paise = parse_whole(row.get("rate_paise", ""), allow_blank=False)
    if rate_paise is None:
        return None, "invalid rate_paise"

    discount_pct = parse_whole(row.get("discount_pct", ""), allow_blank=True)
    if discount_pct is None or discount_pct > 100:
        return None, "invalid discount_pct"

    extras_paise = parse_whole(row.get("extras_paise", ""), allow_blank=True)
    if extras_paise is None:
        return None, "invalid extras_paise"

    cleaned = {
        "booking_id": booking_id,
        "property": prop,
        "guest": guest,
        "check_in": check_in.strftime("%Y-%m-%d"),
        "check_out": check_out.strftime("%Y-%m-%d"),
        "nights": nights,
        "rate_paise": rate_paise,
        "discount_pct": discount_pct,
        "extras_paise": extras_paise,
    }
    return cleaned, None


def generate_bill(cleaned: dict) -> dict:
    """Calculate stay charges, GST, and rupee round-off using integer paise only."""
    nights = cleaned["nights"]
    rate = cleaned["rate_paise"]
    discount = cleaned["discount_pct"]
    extras = cleaned["extras_paise"]

    room_taxable_paise = round_half_up(nights * rate * (100 - discount), 100)

    # Check exact discounted nightly rate against Rs 7,500 without intermediate rounding
    room_gst_pct = 5 if rate * (100 - discount) <= GST_THRESHOLD_PAISE * 100 else 18
    room_gst_paise = round_half_up(room_taxable_paise * room_gst_pct, 100)
    extras_gst_paise = round_half_up(extras * 5, 100)

    # Round final payable amount half-up to the nearest rupee (100 paise)
    unrounded_total = room_taxable_paise + room_gst_paise + extras + extras_gst_paise
    total_paise = round_half_up(unrounded_total, 100) * 100
    round_off_paise = total_paise - unrounded_total

    return {
        "booking_id": cleaned["booking_id"],
        "property": cleaned["property"],
        "guest": cleaned["guest"],
        "nights": nights,
        "room_taxable_paise": room_taxable_paise,
        "room_gst_pct": room_gst_pct,
        "room_gst_paise": room_gst_paise,
        "extras_paise": extras,
        "extras_gst_paise": extras_gst_paise,
        "round_off_paise": round_off_paise,
        "total_paise": total_paise,
    }


def write_outputs(bills_by_id: dict[str, dict], rejects: list[dict]) -> list[dict]:
    """Write bills sorted by booking_id to bills.json and rejected rows to rejects.csv."""
    sorted_bills = [bills_by_id[bid] for bid in sorted(bills_by_id)]

    with open(BILLS_FILE, mode="w", encoding="utf-8") as f:
        json.dump(sorted_bills, f, indent=2, ensure_ascii=False)
        f.write("\n")

    with open(REJECTS_FILE, mode="w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["line", "booking_id", "reason"])
        writer.writeheader()
        writer.writerows(rejects)

    return sorted_bills


def print_summary(bills: list[dict]) -> None:
    """Print property-wise totals in sorted order, formatted in rupees without floats."""
    summary: dict[str, list[int]] = {}
    for b in bills:
        p = b["property"]
        if p not in summary:
            summary[p] = [0, 0, 0, 0, 0]  # [stays, nights, taxable_paise, gst_paise, total_paise]
        summary[p][0] += 1
        summary[p][1] += b["nights"]
        summary[p][2] += b["room_taxable_paise"] + b["extras_paise"]
        summary[p][3] += b["room_gst_paise"] + b["extras_gst_paise"]
        summary[p][4] += b["total_paise"]

    for prop in sorted(summary):
        stays, nights, taxable, gst, total = summary[prop]
        print(
            f"{prop}: stays={stays}, nights={nights}, "
            f"taxable={taxable // 100}.{taxable % 100:02d}, "
            f"gst={gst // 100}.{gst % 100:02d}, "
            f"total={total // 100}.{total % 100:02d}"
        )


def main() -> None:
    """Entry point: parse CLI path, process CSV rows, write outputs, and print summary."""
    if len(sys.argv) != 2:
        print("Usage: python bill.py stays.csv", file=sys.stderr)
        sys.exit(1)

    input_path = sys.argv[1]

    bills_by_id: dict[str, dict] = {}
    seen_ids: set[str] = set()
    rejects: list[dict] = []

    try:
        with open(input_path, mode="r", newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            for row in reader:
                # Use physical CSV line_num so blank lines do not shift reject line numbers
                line_no = reader.line_num
                raw_id = (row.get("booking_id") or "").strip()

                cleaned, reason = clean_and_validate(row, seen_ids)
                if reason is not None or cleaned is None:
                    rejects.append({
                        "line": line_no,
                        "booking_id": raw_id,
                        "reason": reason,
                    })
                    continue

                seen_ids.add(cleaned["booking_id"])
                bills_by_id[cleaned["booking_id"]] = generate_bill(cleaned)
    except OSError as exc:
        print(f"Error reading '{input_path}': {exc}", file=sys.stderr)
        sys.exit(1)

    sorted_bills = write_outputs(bills_by_id, rejects)
    print_summary(sorted_bills)


if __name__ == "__main__":
    main()