"""Small, review-only probe of the Numazu and Ito official tourism listings."""
import argparse
import datetime as dt
import json
from pathlib import Path
import re
import sys
import time
from urllib.parse import urljoin, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

CITIES = {"numazu": "沼津市", "ito": "伊東市"}


def report_for(source, fetcher, parse_detail, make_soup, today, maximum):
    page = fetcher.get(source.url)
    urls = []
    host = urlsplit(source.url).netloc
    for link in make_soup(page.text, "html.parser").select("a[href]"):
        part = urlsplit(urljoin(source.url, link["href"]))
        if part.scheme != "https" or part.netloc != host:
            continue
        if not re.fullmatch(source.detail_pattern, part.path):
            continue
        url = urlunsplit(("https", host, part.path, "", ""))
        if url not in urls:
            urls.append(url)
    if not urls:
        raise ValueError("一覧から詳細ページを特定できません")

    candidates, held = [], []
    for url in urls[:maximum]:
        try:
            page = fetcher.get(url)
            bits = parse_detail(source, url, page.text)
            start, end = (bits["start_date"], bits["end_date"])
            if not start or not end:
                raise ValueError("開催年または日程が複数・不明")
            if dt.date.fromisoformat(end) < today:
                raise ValueError("開催終了")
            if not bits["location"] or any(m in bits["location"] for m in
                                         ("出典を", "未定", "調整中")):
                raise ValueError("会場が未確認")
            candidates.append({
                "title": bits["title"], "city": source.city, "venue": bits["location"],
                "start_date": start, "end_date": end, "source_url": url,
                "source_name": source.name, "checked_on": "", "status": "needs_review",
            })
        except (ValueError, OSError) as exc:
            held.append({"url": url, "reason": str(exc)})
    return {"mode": "unreviewed_candidates", "city": source.city, "date_jst": today.isoformat(),
            "checked_urls": len(urls[:maximum]), "candidates": candidates, "source_holds": held}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", choices=CITIES, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--max-details", type=int, choices=range(1, 6), default=3, metavar="1–5")
    args = p.parse_args(argv)
    if args.out.suffix.lower() != ".json" or args.out.exists():
        p.error("出力には新規の .json ファイルを指定")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    try:
        from bs4 import BeautifulSoup
        from event_sources import Fetcher, SOURCES, parse_detail

        class PreviewFetcher(Fetcher):
            """Keep the existing robots policy; never follow a redirect or retry a denial."""
            def _request(self, url):
                host = urlsplit(url).netloc
                time.sleep(max(0, self.interval - (time.monotonic() - self.last.get(host, 0))))
                self.last[host] = time.monotonic()
                r = self.session.get(url, timeout=8, allow_redirects=False)
                if r.headers.get("x-openai-site-blocked") or r.status_code in (401, 403, 429):
                    raise RuntimeError(f"取得制限 HTTP {r.status_code}。ここで収集を停止")
                if 300 <= r.status_code < 400:
                    raise RuntimeError("リダイレクトは追わず収集を停止")
                if urlsplit(url).path == "/robots.txt" and r.status_code not in (200, 404, 410):
                    raise RuntimeError("robots.txt の取得結果を確認")
                return r

        source = next(s for s in SOURCES if s.city == CITIES[args.source])
        today = dt.datetime.now(ZoneInfo("Asia/Tokyo")).date()
        result = report_for(source, PreviewFetcher(), parse_detail, BeautifulSoup,
                            today, args.max_details)
        with args.out.open("x", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
            f.write("\n")
    except Exception as exc:
        p.exit(2, f"試験収集を中断（DB・公開先は未変更）：{exc}\n")
    print(f"{result['city']}：確認待ち {len(result['candidates'])}件、"
          f"保留 {len(result['source_holds'])}件。公開していません。")


if __name__ == "__main__":
    main()
