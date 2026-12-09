"""Check the official Shizuoka City calendar and export unreviewed candidates."""
import argparse
import datetime as dt
import json
from pathlib import Path
import re
import sys
from zoneinfo import ZoneInfo

DATE_PREFIX = re.compile(r"^(20\d{2})年(\d{1,2})月(\d{1,2})日"
                         r"(?:〜(20\d{2})年(\d{1,2})月(\d{1,2})日)?")


def candidate(source_url, row):
    matched = DATE_PREFIX.match(row["date_str"])
    if matched is None:
        raise ValueError("開催日の形式を確認")
    beginning = dt.date(*map(int, matched.groups()[:3]))
    ending = (dt.date(*map(int, matched.groups()[3:]))
              if matched.group(4) else beginning)
    return {
        "title": row["title"], "city": "静岡市", "venue": row["location"],
        "start_date": beginning.isoformat(), "end_date": ending.isoformat(),
        "source_url": source_url, "source_name": "静岡市公式イベント情報",
        "checked_on": "", "status": "needs_review",
        "time_note": "", "fee": "", "booking": "",
    }


def export_candidates(collect, fetcher, today, maximum):
    rows, held, checked = collect(fetcher, today, maximum)
    return {
        "mode": "unreviewed_candidates",
        "date_jst": today.isoformat(),
        "checked_urls": len(checked),
        "candidates": [candidate(url, row) for url, row, _ in rows],
        "source_holds": held,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--max-details", type=int, default=5, choices=range(1, 11),
                        metavar="1–10")
    args = parser.parse_args(argv)
    if args.out.suffix.lower() != ".json" or args.out.exists():
        parser.error("出力には新規の .json ファイルを指定")
    # Import the existing official-site reader, not its DB update or CLI.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    try:
        from collect_shizuoka_calendar import collect
        from event_sources import Fetcher

        today = dt.datetime.now(ZoneInfo("Asia/Tokyo")).date()
        report = export_candidates(collect, Fetcher(), today, args.max_details)
        with args.out.open("x", encoding="utf-8") as result:
            json.dump(report, result, ensure_ascii=False, indent=2)
            result.write("\n")
    except Exception as exc:
        parser.exit(2, f"収集できませんでした（DBと公開サイトは変更なし）：{exc}\n")
    print(f"確認待ち {len(report['candidates'])}件、収集時の保留 "
          f"{len(report['source_holds'])}件。公開はしていません。")


if __name__ == "__main__":
    main()
