"""API tests for POST /bill and the receptionist check-in / search / checkout workflow."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from backend import db  # noqa: E402
from backend.main import app  # noqa: E402


class TestReceptionAPI(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._prev_db = os.environ.get("RECEPTION_DB_PATH")
        os.environ["RECEPTION_DB_PATH"] = os.path.join(self._tmp.name, "test_reception.db")
        db.init_db(seed=False)
        self.client = TestClient(app)

    def tearDown(self) -> None:
        if self._prev_db is None:
            os.environ.pop("RECEPTION_DB_PATH", None)
        else:
            os.environ["RECEPTION_DB_PATH"] = self._prev_db
        self._tmp.cleanup()

    def test_post_bill_worked_examples_and_validation(self) -> None:
        r1 = self.client.post(
            "/bill",
            json={
                "booking_id": "B1001",
                "property": "BLR1",
                "guest": "Asha Rao",
                "room_type": "Deluxe",
                "check_in": "2026-11-03",
                "check_out": "2026-11-05",
                "rate_paise": 450000,
                "discount_pct": 0,
                "extras_paise": 120000,
            },
        )
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(
            r1.json(),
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

        # Worked example B1007 with lowercase property and blank-style zero extras
        r2 = self.client.post(
            "/bill",
            json={
                "booking_id": "B1007",
                "property": " blr1 ",
                "guest": "Kavya Hegde",
                "check_in": "2026-11-20",
                "check_out": "2026-11-23",
                "rate_paise": 333333,
                "discount_pct": 7,
                "extras_paise": 0,
            },
        )
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json()["property"], "BLR1")
        self.assertEqual(r2.json()["room_taxable_paise"], 929999)
        self.assertEqual(r2.json()["round_off_paise"], 1)
        self.assertEqual(r2.json()["total_paise"], 976500)

        # Validation failures must return 422 using bill.py rules
        for bad_payload in [
            {"booking_id": "X1", "property": "BLR1", "guest": "A", "check_in": "2026-11-10", "check_out": "2026-11-10", "rate_paise": 100000},
            {"booking_id": "X2", "property": "BLR1", "guest": "A", "check_in": "2026-02-29", "check_out": "2026-03-01", "rate_paise": 100000},
            {"booking_id": "X3", "property": "BLR1", "guest": "A", "check_in": "2026-11-01", "check_out": "2026-11-02", "rate_paise": -500},
            {"booking_id": "X4", "property": "BLR1", "guest": "A", "check_in": "2026-11-01", "check_out": "2026-11-02", "rate_paise": True},
            {"booking_id": "X5", "property": "BLR1", "guest": "A", "check_in": "2026-11-01", "check_out": "2026-11-02", "rate_paise": 100000, "discount_pct": 105},
        ]:
            resp = self.client.post("/bill", json=bad_payload)
            self.assertEqual(resp.status_code, 422)

    def test_reception_checkin_search_checkout_and_bill_flow(self) -> None:
        # 1. Check in two guests
        c1 = self.client.post(
            "/api/checkins",
            json={
                "booking_id": "B3001",
                "property": " blr1 ",
                "guest": "Priya Menon",
                "room_type": "Suite",
                "check_in": "2026-12-17",
                "check_out": "2026-12-19",
                "rate_paise": 800000,
                "discount_pct": 10,
                "extras_paise": 0,
            },
        )
        self.assertEqual(c1.status_code, 201)
        self.assertEqual(c1.json()["property"], "BLR1")
        self.assertEqual(c1.json()["status"], "checked_in")

        # Duplicate booking_id must fail with 409
        dup = self.client.post(
            "/api/checkins",
            json={
                "booking_id": "B3001",
                "property": "BLR1",
                "guest": "Other Guest",
                "check_in": "2026-12-17",
                "check_out": "2026-12-18",
                "rate_paise": 200000,
            },
        )
        self.assertEqual(dup.status_code, 409)

        # 2. Search guest by partial name
        search = self.client.get("/api/stays", params={"q": "priya", "status": "checked_in"})
        self.assertEqual(search.status_code, 200)
        stays = search.json()["stays"]
        self.assertEqual(len(stays), 1)
        self.assertEqual(stays[0]["booking_id"], "B3001")

        # 3. Preview checkout with added extras before settling
        preview = self.client.post(
            "/api/stays/preview",
            json={
                "booking_id": "B3001",
                "property": "BLR1",
                "guest": "Priya Menon",
                "check_in": "2026-12-17",
                "check_out": "2026-12-19",
                "rate_paise": 800000,
                "discount_pct": 10,
                "extras_paise": 50000,
            },
        )
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.json()["room_gst_pct"], 5)  # 720000 <= 750000
        self.assertEqual(preview.json()["total_paise"], 1564500)  # 1440000 + 72000 + 50000 + 2500

        # 4. Complete checkout and verify stored bill
        checkout = self.client.post(
            "/api/stays/B3001/checkout",
            json={"check_out": "2026-12-19", "discount_pct": 10, "extras_paise": 50000},
        )
        self.assertEqual(checkout.status_code, 200)
        data = checkout.json()
        self.assertEqual(data["status"], "checked_out")
        self.assertEqual(data["bill"]["total_paise"], 1564500)

        # Fetch bill for printing
        bill_get = self.client.get("/api/stays/B3001/bill")
        self.assertEqual(bill_get.status_code, 200)
        self.assertEqual(bill_get.json()["bill"]["booking_id"], "B3001")

        # Double checkout blocked
        again = self.client.post("/api/stays/B3001/checkout", json={})
        self.assertEqual(again.status_code, 409)

    def test_open_checkin_without_checkout_or_extras_then_settle_at_checkout(self) -> None:
        # Check in with ONLY check_in (check_out omitted/null, no initial extras)
        checkin = self.client.post(
            "/api/checkins",
            json={
                "booking_id": "B4001",
                "property": "mys1",
                "guest": "Chinmay",
                "room_type": "Standard",
                "check_in": "2026-12-15",
                "check_out": None,
                "rate_paise": 550000,
                "discount_pct": 10,
            },
        )
        self.assertEqual(checkin.status_code, 201)
        body = checkin.json()
        self.assertEqual(body["property"], "MYS1")
        self.assertIsNone(body["check_out"])
        self.assertIsNone(body["nights"])
        self.assertEqual(body["status"], "checked_in")

        # Trying to check out an open stay without providing check_out must return 422
        missing_out = self.client.post("/api/stays/B4001/checkout", json={"extras_paise": 50000})
        self.assertEqual(missing_out.status_code, 422)

        # At checkout, enter check_out and extras_paise
        # 2 nights * 550000 * 90% = 990000; 5% GST = 49500; extras = 50000; extras GST = 2500 -> 1092000
        settled = self.client.post(
            "/api/stays/B4001/checkout",
            json={"check_out": "2026-12-17", "extras_paise": 50000},
        )
        self.assertEqual(settled.status_code, 200)
        settled_data = settled.json()
        self.assertEqual(settled_data["nights"], 2)
        self.assertEqual(settled_data["check_out"], "2026-12-17")
        self.assertEqual(settled_data["extras_paise"], 50000)
        self.assertEqual(settled_data["bill"]["total_paise"], 1092000)

    def test_frontend_static_assets_served(self) -> None:
        for path, expected_ct in [
            ("/", "text/html"),
            ("/styles.css", "text/css"),
            ("/app.js", "javascript"),
            ("/assets/krimson-logo.png", "image/png"),
        ]:
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200, msg=f"Failed path {path}")
            self.assertIn(expected_ct, resp.headers.get("content-type", "").lower())


if __name__ == "__main__":
    unittest.main()
