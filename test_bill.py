"""Unit and CSV integration tests for bill.py.

Organized around the four error-prone areas of the billing specification:
1. Money & rounding edge cases (half-up vs banker's rounding, rupee round-offs, zero stays)
2. Rs 7,500 GST boundary (inclusive threshold, discount crossover, sub-paisa precision)
3. Input validation & rejection rules (duplicates, strict dates, ASCII whole numbers)
4. CSV I/O, property normalization, summary zero-padding, BOM, and multi-file isolation
"""

from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
import tempfile
import unittest

import bill

BILL_SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bill.py")
CSV_HEADER = (
    "booking_id,property,guest,room_type,check_in,check_out,"
    "rate_paise,discount_pct,extras_paise\n"
)


def make_row(**overrides: str) -> dict[str, str]:
    """Return a valid baseline stay row dict with optional field overrides."""
    row = {
        "booking_id": "B2001",
        "property": "BLR1",
        "guest": "Test Guest",
        "room_type": "Deluxe",
        "check_in": "2026-11-10",
        "check_out": "2026-11-12",
        "rate_paise": "300000",
        "discount_pct": "0",
        "extras_paise": "0",
    }
    row.update(overrides)
    return row


def run_bill_csv(csv_content: str, tmp_dir: str, filename: str = "input.csv") -> tuple[list[dict], list[dict], str]:
    """Write csv_content to tmp_dir/filename, execute bill.py, and return (bills, rejects, stdout)."""
    csv_path = os.path.join(tmp_dir, filename)
    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        f.write(csv_content)

    proc = subprocess.run(
        [sys.executable, BILL_SCRIPT, csv_path],
        cwd=tmp_dir,
        check=True,
        capture_output=True,
        text=True,
    )
    with open(os.path.join(tmp_dir, "bills.json"), encoding="utf-8") as f:
        bills = json.load(f)
    with open(os.path.join(tmp_dir, "rejects.csv"), encoding="utf-8", newline="") as f:
        rejects = list(csv.DictReader(f))
    return bills, rejects, proc.stdout


def bill_from_row(**overrides: str) -> dict:
    """Validate and bill a single row dict, asserting that validation passes."""
    cleaned, reason = bill.clean_and_validate(make_row(**overrides), set())
    assert reason is None and cleaned is not None, f"Unexpected rejection: {reason}"
    return bill.generate_bill(cleaned)


class TestHotelBilling(unittest.TestCase):
    # --- 1. Worked Examples & Rounding Math ---

    def test_worked_examples(self) -> None:
        """Matches worked examples B1001 and B1007 from TASK.md down to every paisa."""
        b1001 = bill_from_row(
            booking_id="B1001",
            property="BLR1",
            guest="Asha Rao",
            check_in="2026-11-03",
            check_out="2026-11-05",
            rate_paise="450000",
            discount_pct="0",
            extras_paise="120000",
        )
        self.assertEqual(
            b1001,
            {
                "booking_id": "B1001",
                "property": "BLR1",
                "guest": "Asha Rao",
                "nights": 2,
                "room_taxable_paise": 900000,
                "room_gst_pct": 5,
                "room_gst_paise": 45000,
                "extras_paise": 120000,
                "extras_gst_paise": 6000,
                "round_off_paise": 0,
                "total_paise": 1071000,
            },
        )

        b1007 = bill_from_row(
            booking_id="B1007",
            property=" blr1 ",
            guest="Kavya Hegde",
            check_in="2026-11-20",
            check_out="2026-11-23",
            rate_paise="333333",
            discount_pct="7",
            extras_paise="",
        )
        self.assertEqual(
            b1007,
            {
                "booking_id": "B1007",
                "property": "BLR1",
                "guest": "Kavya Hegde",
                "nights": 3,
                "room_taxable_paise": 929999,
                "room_gst_pct": 5,
                "room_gst_paise": 46500,
                "extras_paise": 0,
                "extras_gst_paise": 0,
                "round_off_paise": 1,
                "total_paise": 976500,
            },
        )

    def test_round_half_up_beats_bankers_rounding(self) -> None:
        """0.5 on an even integer always rounds up for room charge, GST, and rupee total."""
        # Room charge even .5: 1 * 40030 * 95 / 100 = 38028.5 -> 38029 (round() would give 38028)
        # Extras GST even .5: 50 * 5 / 100 = 2.5 -> 3 (round() would give 2)
        room_half_up = bill_from_row(
            check_in="2026-11-10",
            check_out="2026-11-11",
            rate_paise="40030",
            discount_pct="5",
            extras_paise="50",
        )
        self.assertEqual(room_half_up["room_taxable_paise"], 38029)
        self.assertEqual(room_half_up["extras_gst_paise"], 3)

        # Room GST even .5: 250050 * 5 / 100 = 12502.5 -> 12503 (round() would give 12502)
        gst_half_up = bill_from_row(
            check_in="2026-11-10",
            check_out="2026-11-11",
            rate_paise="250050",
        )
        self.assertEqual(gst_half_up["room_gst_paise"], 12503)

        # Rupee total even .50: 9500 + 475 + 262 + 13 = 10250 -> 10300 (+50, not 10200)
        rupee_half_up = bill_from_row(
            check_in="2026-11-10",
            check_out="2026-11-11",
            rate_paise="10000",
            discount_pct="5",
            extras_paise="262",
        )
        self.assertEqual(rupee_half_up["total_paise"], 10300)
        self.assertEqual(rupee_half_up["round_off_paise"], 50)

    def test_negative_and_positive_round_off(self) -> None:
        """Checks -49, +50, and 0 rupee round-offs plus zero-value valid stays."""
        # ...49 paise: 9570 + 479 = 10049 -> rounds down to 10000 (-49)
        down_bill = bill_from_row(
            check_in="2026-11-10",
            check_out="2026-11-11",
            rate_paise="9570",
        )
        self.assertEqual(down_bill["round_off_paise"], -49)
        self.assertEqual(down_bill["total_paise"], 10000)

        # ...50 paise: 10250 -> rounds up to 10300 (+50)
        up_bill = bill_from_row(
            check_in="2026-11-10",
            check_out="2026-11-11",
            rate_paise="10000",
            discount_pct="5",
            extras_paise="262",
        )
        self.assertEqual(up_bill["round_off_paise"], 50)
        self.assertEqual(up_bill["total_paise"], 10300)

        # ...00 paise: 10000 + 500 = 10500 -> round_off_paise = 0
        exact_bill = bill_from_row(
            check_in="2026-11-10",
            check_out="2026-11-11",
            rate_paise="10000",
        )
        self.assertEqual(exact_bill["round_off_paise"], 0)
        self.assertEqual(exact_bill["total_paise"], 10500)

        # Zero-rate stay with extras still bills extras and uses 5% room slab
        zero_rate = bill_from_row(
            check_in="2026-11-10",
            check_out="2026-11-12",
            rate_paise="0",
            extras_paise="2000",
        )
        self.assertEqual(zero_rate["room_taxable_paise"], 0)
        self.assertEqual(zero_rate["room_gst_pct"], 5)
        self.assertEqual(zero_rate["extras_gst_paise"], 100)
        self.assertEqual(zero_rate["total_paise"], 2100)

        # 100% discount stay zeroes room charge and room GST
        full_discount = bill_from_row(rate_paise="900000", discount_pct="100", extras_paise="0")
        self.assertEqual(full_discount["room_taxable_paise"], 0)
        self.assertEqual(full_discount["room_gst_paise"], 0)
        self.assertEqual(full_discount["total_paise"], 0)

    def test_stay_level_vs_per_night_rounding(self) -> None:
        """Multiplying by nights before dividing by 100 avoids per-night rounding drift."""
        # 3 * 313131 * 99 / 100 = 929999.07 -> 929999 (per-night rounding would give 930000)
        stay = bill_from_row(
            check_in="2026-11-01",
            check_out="2026-11-04",
            rate_paise="313131",
            discount_pct="1",
        )
        self.assertEqual(stay["nights"], 3)
        self.assertEqual(stay["room_taxable_paise"], 929999)

    # --- 2. Rs 7,500 GST Threshold ---

    def test_gst_slab_boundary_and_discount_crossover(self) -> None:
        """Tests <= 750000 (5%), 750001 (18%), discount crossover, and sub-paisa 750000.24."""
        cases = [
            ("exact_7500", "750000", "0", 5),
            ("one_paisa_above_7500", "750001", "0", 18),
            ("discount_crosses_to_7500", "1000000", "25", 5),
            ("sub_paisa_below_7500", "757575", "1", 5),   # 749,999.25 paise -> 5%
            ("sub_paisa_above_7500", "757576", "1", 18),  # 750,000.24 paise -> 18%
        ]
        for label, rate, discount, expected_pct in cases:
            with self.subTest(label=label):
                billed = bill_from_row(rate_paise=rate, discount_pct=discount)
                self.assertEqual(billed["room_gst_pct"], expected_pct)

    # --- 3. Input Validation & Defaults ---

    def test_validation_rejects_and_defaults(self) -> None:
        """Verifies valid defaults/edge dates and rejects every invalid date and numeric input."""
        # Valid edge cases: blank discount/extras, 0/100 discount, leap Feb 29, year-crossing
        blank_defaults = bill_from_row(discount_pct="", extras_paise="")
        self.assertEqual(blank_defaults["room_taxable_paise"], 600000)
        self.assertEqual(blank_defaults["extras_paise"], 0)

        leap = bill_from_row(check_in="2024-02-29", check_out="2024-03-01", discount_pct="0")
        self.assertEqual(leap["nights"], 1)

        year_cross = bill_from_row(check_in="2026-12-30", check_out="2027-01-02")
        self.assertEqual(year_cross["nights"], 3)

        bad_cases = [
            ("blank_id", make_row(booking_id="  ")),
            ("non_leap_feb29", make_row(check_in="2026-02-29", check_out="2026-03-01")),
            ("april_31", make_row(check_in="2026-04-31", check_out="2026-05-02")),
            ("month_13", make_row(check_in="2026-13-01", check_out="2026-13-02")),
            ("unpadded_date", make_row(check_in="2026-1-5", check_out="2026-1-7")),
            ("space_padded_date", make_row(check_in="2026-11- 3", check_out="2026-11-05")),
            ("dd_mm_yyyy_date", make_row(check_in="05-11-2026", check_out="07-11-2026")),
            ("zero_nights", make_row(check_in="2026-11-10", check_out="2026-11-10")),
            ("negative_nights", make_row(check_in="2026-11-12", check_out="2026-11-10")),
            ("blank_rate", make_row(rate_paise="")),
            ("negative_rate", make_row(rate_paise="-100")),
            ("negative_discount", make_row(discount_pct="-5")),
            ("negative_extras", make_row(extras_paise="-10")),
            ("decimal_rate_dot_zero", make_row(rate_paise="100.0")),
            ("decimal_rate_half", make_row(rate_paise="10.5")),
            ("alpha_rate", make_row(rate_paise="free")),
            ("discount_101", make_row(discount_pct="101")),
            ("unicode_superscript", make_row(rate_paise="²")),
            ("non_ascii_digits", make_row(extras_paise="١٢")),
        ]
        for label, row in bad_cases:
            with self.subTest(label=label):
                cleaned, reason = bill.clean_and_validate(row, set())
                self.assertIsNone(cleaned)
                self.assertIsNotNone(reason)

    # --- 4. Duplicates, CSV Grouping, Line Numbers & Outputs ---

    def test_duplicate_booking_id_and_property_normalization(self) -> None:
        """Tests duplicate ID rules, trimmed IDs, property collapsing, sorted output, and line numbers."""
        csv_data = (
            CSV_HEADER
            + "B1001, blr1 ,First Valid,Std,2026-11-01,2026-11-02,100000,0,0\n"
            + " B1001 ,BLR1,Whitespace Dup,Std,2026-11-03,2026-11-04,200000,0,0\n"
            + "B1002,Blr1,Bad First Row,Std,2026-11-01,2026-11-02,-500,0,0\n"
            + "B1002,BLR1,Good Second Row,Std,2026-11-01,2026-11-02,1000,0,5\n"
            + "B1003,mys1,Zero Stay,Std,2026-11-05,2026-11-06,0,0,0\n"
            + "B1004,blr1,Invalid Date,Std,2026-04-31,2026-05-01,100000,0,0\n"
            + "B1005,Blr1,After Reject,Std,2026-11-07,2026-11-08,1000,0,0\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            bills, rejects, stdout = run_bill_csv(csv_data, tmp)

        # B1001 kept first; B1002 recovered on line 5 after bad line 4; B1003/B1005 kept
        self.assertEqual([b["booking_id"] for b in bills], ["B1001", "B1002", "B1003", "B1005"])
        self.assertEqual(
            [(r["line"], r["booking_id"], r["reason"]) for r in rejects],
            [
                ("3", "B1001", "duplicate booking_id"),
                ("4", "B1002", "invalid rate_paise"),
                ("7", "B1004", "invalid date (expected real YYYY-MM-DD)"),
            ],
        )

        # Check property normalization (" blr1 "/"Blr1"/"BLR1" -> "BLR1"), sorted order,
        # and zero-padded paise (1020.05 and 0.00):
        self.assertEqual(
            stdout.strip().splitlines(),
            [
                "BLR1: stays=3, nights=3, taxable=1020.05, gst=51.00, total=1072.00",
                "MYS1: stays=1, nights=1, taxable=0.00, gst=0.00, total=0.00",
            ],
        )

    def test_csv_bom_empty_file_and_second_run_isolation(self) -> None:
        """Handles UTF-8 BOM, header-only CSVs, and isolated sequential runs."""
        with tempfile.TemporaryDirectory() as tmp:
            # First run with UTF-8 BOM on header
            bom_csv = "\ufeff" + CSV_HEADER + "B900,BLR1,Bom Guest,Std,2026-11-01,2026-11-02,100000,0,0\n"
            bills1, rejects1, stdout1 = run_bill_csv(bom_csv, tmp, "bom.csv")
            self.assertEqual(len(bills1), 1)
            self.assertEqual(bills1[0]["booking_id"], "B900")
            self.assertEqual(rejects1, [])
            self.assertIn("BLR1: stays=1", stdout1)

            # Second run in the same directory with header-only CSV must overwrite prior bills.json
            bills2, rejects2, stdout2 = run_bill_csv(CSV_HEADER, tmp, "empty.csv")
            self.assertEqual(bills2, [])
            self.assertEqual(rejects2, [])
            self.assertEqual(stdout2, "")


if __name__ == "__main__":
    unittest.main()
