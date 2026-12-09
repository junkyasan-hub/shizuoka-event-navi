import datetime as dt
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.prepare_event_drafts import prepare
from scripts.collect_shizuoka_review_candidates import export_candidates

TODAY = dt.date(2026, 12, 9)
GOOD = {
    "title":"冬の催し", "city":"静岡市", "venue":"試験会場",
    "start_date":"2026-12-19", "end_date":"2026-12-19",
    "checked_on":"2026-12-09", "status":"scheduled",
    "source_url":"https://example.org/event/19", "source_name":"主催者",
}


class DraftTests(unittest.TestCase):
    def test_template_never_assumes_free_or_booking(self):
        result = prepare([GOOD], TODAY)
        item = result["drafts"][0]["manual_change"]
        self.assertEqual(item["fields"]["official_url"], GOOD["source_url"])
        self.assertEqual(item["fields"]["date_str"], "2026年12月19日")
        self.assertIn("予約・参加条件：公式案内をご確認ください", item["fields"]["description"])
        self.assertNotIn("無料", item["fields"]["description"])
        self.assertEqual(result["mode"], "review_only")

    def test_required_and_bad_inputs(self):
        for patch in [
            {"venue":""}, {"venue":"会場未定"}, {"checked_on":"2026-12-01"},
            {"checked_on":"2026-12-10"}, {"start_date":"12月19日"},
            {"end_date":"2026-12-39"}, {"end_date":"2026-12-10"},
            {"start_date":"2026-12-02","end_date":"2026-12-03"},
            {"status":"cancelled"}, {"status":"postponed"}, {"city":"東京"},
            {"source_url":"https://example.org/"}, {"source_url":"http://example.org/event/19"},
            {"source_url":"https://user@example.org/event/19"},
            {"time_note":"<script>"}, {"article_body":"転載文"},
        ]:
            with self.subTest(patch=patch):
                result = prepare([dict(GOOD, **patch)], TODAY)
                self.assertEqual(len(result["held"]), 1)
                self.assertEqual(result["drafts"], [])

    def test_exact_duplicates_are_collapsed(self):
        result = prepare([GOOD, dict(GOOD, source_url="https://example.net/events/19")], TODAY)
        self.assertEqual(result["duplicate_rows"], 1)
        self.assertEqual(len(result["drafts"]), 1)

    def test_conflicts_hold_even_if_one_candidate_is_cancelled(self):
        for patch in [
            {"venue":"別会場"},
            {"start_date":"2026-12-20", "end_date":"2026-12-20"},
            {"status":"cancelled"},
        ]:
            with self.subTest(patch=patch):
                result = prepare([GOOD, dict(GOOD, **patch)], TODAY)
                self.assertEqual(len(result["held"]), 2)
                self.assertFalse(result["drafts"])

    def test_range_has_notice_and_unknown_fee_uses_source(self):
        row = dict(GOOD, end_date="2026-12-20", fee="確認中")
        fields = prepare([row], TODAY)["drafts"][0]["manual_change"]["fields"]
        self.assertIn("期間内の実施日", fields["description"])
        self.assertEqual(fields["fee"], "公式案内をご確認ください")

    def test_collected_item_is_held_until_reviewed(self):
        def collector(fetcher, today, maximum):
            self.assertEqual(maximum, 2)
            row = {"title": "試験イベント", "location": "試験会場",
                   "date_str": "2026年12月19日〜2026年12月20日 09:00／注記"}
            return ([("https://www.city.shizuoka.lg.jp/s1/s2.html", row, "sha")],
                    [{"url": "https://www.city.shizuoka.lg.jp/s1/s3.html", "reason": "不明"}],
                    ["one", "two"])

        report = export_candidates(collector, object(), TODAY, 2)
        self.assertEqual(report["checked_urls"], 2)
        self.assertEqual(len(report["source_holds"]), 1)
        self.assertEqual(report["candidates"][0]["end_date"], "2026-12-20")
        self.assertFalse(prepare(report["candidates"], TODAY)["drafts"])
        verified = dict(report["candidates"][0], checked_on="2026-12-09", status="scheduled")
        self.assertEqual(len(prepare([verified], TODAY)["drafts"]), 1)

    def test_cli_does_not_overwrite_files(self):
        script = Path(__file__).resolve().parents[1] / "scripts" / "prepare_event_drafts.py"
        with tempfile.TemporaryDirectory() as cwd:
            inp, out = (Path(cwd) / n for n in ("input.json", "report.json"))
            inp.write_text(json.dumps([]), encoding="utf-8")
            out.write_text("original", encoding="utf-8")
            p = subprocess.run([sys.executable, str(script), "--input", str(inp),
                                "--out", str(out)], capture_output=True)
            self.assertEqual(p.returncode, 2)
            self.assertEqual(out.read_text(encoding="utf-8"), "original")
            self.assertEqual(inp.read_text(encoding="utf-8"), "[]")


if __name__ == "__main__":
    unittest.main()
