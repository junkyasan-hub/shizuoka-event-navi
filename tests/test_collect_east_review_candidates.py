import datetime as dt
from types import SimpleNamespace
import unittest

from scripts.collect_east_review_candidates import report_for
from scripts.prepare_event_drafts import prepare


class TestEasternReview(unittest.TestCase):
    def test_only_same_host_and_cap_and_never_verified(self):
        source = SimpleNamespace(url="https://example.org/event", city="伊東市", name="試験",
                                 detail_pattern=r"/event/\d+")
        urls = ["/event/1?query=x", "/event/1#fragment", "/event/2", "/event/3",
                "//not.example.org/event/4", "http://example.org/event/5"]
        seen = []

        def get(url):
            seen.append(url)
            return SimpleNamespace(text=url)

        def parser(src, url, html):
            if url.endswith("/2"):
                return {"title": "年なし", "start_date": "", "end_date": ""}
            return {"title": "試験行事", "start_date": "2026-12-19",
                    "end_date": "2026-12-19", "location": "試験会場"}

        def soup(html, parser):
            return SimpleNamespace(select=lambda query: [{"href": url} for url in urls])

        today = dt.date(2026, 12, 9)
        result = report_for(source, SimpleNamespace(get=get), parser, soup, today, 2)
        self.assertEqual(seen, [source.url, "https://example.org/event/1",
                                "https://example.org/event/2"])
        self.assertEqual(result["checked_urls"], 2)
        self.assertEqual(len(result["source_holds"]), 1)
        self.assertEqual(len(result["candidates"]), 1)
        self.assertFalse(prepare(result["candidates"], today)["drafts"])


if __name__ == "__main__":
    unittest.main()
