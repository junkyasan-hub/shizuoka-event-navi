import datetime as dt
import sqlite3
from pathlib import Path
import unittest
from unittest.mock import patch
import json

from event_availability import normalize_schedule, open_periods
from publication_gate import approved_rows
from scripts.prepare_event_drafts import prepare


PILOT = json.loads((Path(__file__).resolve().parents[1] /
                    'pilots/2026-12-09/verified-facts.json').read_text())


def includes(periods, day):
    return any(a <= day <= b for a, b in periods)


class AvailabilityTests(unittest.TestCase):
    def test_year_end_closure_and_special_opening(self):
        f = PILOT[1]
        p = open_periods(f["schedule"], f["start_date"], f["end_date"])
        for day in ("2026-12-27", "2027-01-02", "2027-01-11"):
            self.assertTrue(includes(p, day), day)
        for day in ("2026-12-28", "2026-12-31", "2027-01-01", "2027-01-04", "2027-01-12"):
            self.assertFalse(includes(p, day), day)

    def test_single_closed_date_creates_no_interval(self):
        self.assertEqual(open_periods({"closed_dates": ["2026-12-14"]},
                                      "2026-12-14", "2026-12-14"), [])

    def test_malformed_or_contradictory_metadata_rejected(self):
        for rules in (None, {}, {"closed_weekdays": [True]}, {"closed_weekdays": [0]},
                      {"closed_dates": ["2026-12-25"]}, {"open_dates": ["2026-12-32"]},
                      {"closed_dates": ["2026-12-11"], "open_dates": ["2026-12-11"]}):
            with self.subTest(rules=rules), self.assertRaises(ValueError):
                normalize_schedule(rules, "2026-12-10", "2026-12-13")

    def test_closed_schedule_is_not_promoted_to_publication(self):
        today = dt.date(2026, 12, 9)
        f = PILOT[1]
        drafts = prepare([f], today)
        self.assertEqual(drafts["drafts"][0]["review_schedule"], f["schedule"])
        self.assertEqual(drafts["drafts"][0]["manual_change"]["action"], "add")
        conflicting = dict(f, schedule={"closed_weekdays": [2]})
        self.assertFalse(prepare([f, conflicting], today)["drafts"])

    def test_only_exact_fresh_review_carries_schedule(self):
        row = {"id": 1, "item_type": "event", "title": "展示",
               "official_url": "https://example.org/event/1", "date_str": "2026年12月12日"}
        schedule = {"closed_dates": ["2026-12-12"]}
        review = {"source_url": row["official_url"], "record": row,
                  "checked_on": "2026-12-09", "schedule": schedule}
        with sqlite3.connect(":memory:") as conn, patch("publication_gate.reviews", return_value=[review]):
            self.assertEqual(approved_rows(conn, [row], dt.date(2026, 12, 9))[0]["verified_schedule"],
                             schedule)
            self.assertFalse(approved_rows(conn, [row], dt.date(2026, 12, 17)))
            self.assertFalse(approved_rows(conn, [dict(row,title="別の展示")], dt.date(2026, 12, 9)))


if __name__ == "__main__":
    unittest.main()
