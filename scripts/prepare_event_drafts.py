"""Make review-only Japanese event drafts from structured, sourced facts."""
import argparse
import datetime as dt
import json
from pathlib import Path
import re
import sys
import unicodedata
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from event_availability import normalize_schedule

CITY_NAMES = frozenset("""
静岡市 浜松市 沼津市 熱海市 三島市 富士宮市 伊東市 島田市 富士市 磐田市 焼津市
掛川市 藤枝市 御殿場市 袋井市 下田市 裾野市 湖西市 伊豆市 御前崎市 菊川市
伊豆の国市 牧之原市 東伊豆町 河津町 南伊豆町 松崎町 西伊豆町 函南町 清水町
長泉町 小山町 吉田町 川根本町 森町
""".split())
REQUIRED = ("title", "city", "venue", "start_date", "end_date", "source_url",
            "source_name", "checked_on", "status")
OPTIONAL = ("time_note", "fee", "booking")
UNKNOWN = "未定", "不明", "調整中", "確認中", "未確認", "要確認"
HOLD_STATUS = "中止", "延期", "休止"


def field(row, key, limit=220):
    value = row.get(key, "")
    if not isinstance(value, str):
        raise ValueError(f"{key} は文字列で指定")
    value = value.strip()
    if len(value) > limit or any(c in "<>" or unicodedata.category(c).startswith("C")
                                 for c in value):
        raise ValueError(f"{key} に使用できない文字、または文字数超過")
    return value


def iso_date(value):
    if not re.fullmatch(r"20[0-9]{2}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("日付は年を含む YYYY-MM-DD 形式で指定")
    return dt.date.fromisoformat(value)


def safe_source(value):
    if any(c.isspace() or c == "\\" for c in value):
        return False
    try:
        u = urlsplit(value)
        return (u.scheme == "https" and u.username is None and u.password is None
                and u.port in (None, 443) and bool(u.hostname)
                and bool(re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", u.hostname))
                and bool(u.path not in ("", "/") or u.query))
    except ValueError:
        return False


def key_text(text):
    return "".join(unicodedata.normalize("NFKC", text).casefold().split())


def normalize(row, today):
    if not isinstance(row, dict):
        raise ValueError("候補はオブジェクトで指定")
    if set(row) - set(REQUIRED + OPTIONAL + ('schedule',)):
        raise ValueError("未対応の項目（元記事の本文や画像は入力しない）")
    out = {k: field(row, k, 1500 if k == "source_url" else 220)
           for k in REQUIRED + OPTIONAL}
    missing = [k for k in REQUIRED if not out[k]]
    if missing:
        raise ValueError("必須項目が不足：" + "、".join(missing))
    if out["status"] != "scheduled":
        raise ValueError("開催予定の確認が未完了・中止・延期のため保留")
    if out["city"] not in CITY_NAMES:
        raise ValueError("静岡県内の市町名を確認")
    if any(word in out[k] for word in UNKNOWN + HOLD_STATUS
           for k in ("title", "venue", "time_note")):
        raise ValueError("イベント名・会場・時間の変更や未確認情報を要確認")
    start, end, checked = (iso_date(out[k]) for k in ("start_date", "end_date", "checked_on"))
    if end < start:
        raise ValueError("終了日が開始日より前")
    if end < today:
        raise ValueError("開催期間が終了済み")
    if not 0 <= (today - checked).days <= 7:
        raise ValueError("出典の確認日が未来、または確認から7日超")
    if not safe_source(out["source_url"]):
        raise ValueError("出典は公式の詳細ページのHTTPS URLを指定")
    if "schedule" in row:
        try:
            out["schedule"] = normalize_schedule(row["schedule"], out["start_date"], out["end_date"])
        except ValueError as err:
            raise ValueError(f"休館日の入力を確認：{err}") from err
    for k in OPTIONAL:
        if any(word in out[k] for word in HOLD_STATUS):
            raise ValueError("中止・延期・休止に関する情報を要確認")
        if any(word in out[k] for word in UNKNOWN):
            out[k] = ""
    return out


def jp(value):
    date = iso_date(value)
    return f"{date.year}年{date.month}月{date.day}日"


def make_draft(facts):
    start, end = jp(facts["start_date"]), jp(facts["end_date"])
    dates = start if start == end else f"{start}〜{end}"
    unknown = "公式案内をご確認ください"
    body = "\n".join([
        f"日程：{dates}" + ("（期間内の実施日は公式案内をご確認ください）" if start != end else ""),
        f"会場：{facts['venue']}（{facts['city']}）",
        f"時間：{facts['time_note'] or unknown}",
        f"料金：{facts['fee'] or unknown}",
        f"予約・参加条件：{facts['booking'] or unknown}",
        f"出典：{facts['source_name']}（{jp(facts['checked_on'])}確認）",
        "開催状況は、出発前に出典の最新情報をご確認ください。",
    ])
    return {
        "facts": facts,
        **({"review_schedule": facts["schedule"]} if "schedule" in facts else {}),
        "manual_change": {"action": "add", "fields": {
            "title": facts["title"], "city": facts["city"], "location": facts["venue"],
            "date_str": dates, "official_url": facts["source_url"],
            "summary": f"{facts['city']}の{facts['venue']}で開催予定です。",
            "description": body, "fee": facts["fee"] or unknown,
            "parking_info": unknown, "target_age": unknown,
        }},
    }


def prepare(records, today):
    if not isinstance(records, list):
        raise ValueError("入力JSONは候補の配列で指定")
    groups = {}
    uncertain_groups = set()
    held = []
    duplicates = 0
    for index, row in enumerate(records, 1):
        try:
            f = normalize(row, today)
            key = tuple(key_text(f[k]) for k in ("city", "title"))
            groups.setdefault(key, []).append((index, f))
        except ValueError as err:
            held.append({"row": index, "reason": str(err)})
            if isinstance(row, dict) and all(isinstance(row.get(k), str) and row[k].strip()
                                             for k in ("city", "title")):
                uncertain_groups.add(tuple(key_text(row[k]) for k in ("city", "title")))

    drafts = []
    for key, group in groups.items():
        _, first = group[0]
        if key in uncertain_groups:
            held.extend({"row": i, "reason": "同じ候補に確認できない記録がある"}
                        for i, _ in group)
            continue
        comparable = ("venue", "start_date", "end_date", *OPTIONAL)
        if any(tuple(key_text(f[k]) for k in comparable) !=
               tuple(key_text(first[k]) for k in comparable) or f.get("schedule") != first.get("schedule")
               for _, f in group[1:]):
            held.extend({"row": i, "reason": "同じ候補の会場・日程・参加条件が不一致"}
                        for i, _ in group)
        else:
            duplicates += len(group) - 1
            drafts.append(make_draft(first))

    return {"mode": "review_only", "date_jst": today.isoformat(),
            "drafts": drafts, "held": sorted(held, key=lambda x: x["row"]),
            "duplicate_rows": duplicates}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path,
                        help="新規のレビュー用JSONファイル。既存ファイルは変更しません。")
    args = parser.parse_args(argv)
    try:
        if args.out.suffix.lower() != ".json":
            raise ValueError("出力には新規の .json ファイルを指定")
        records = json.loads(args.input.read_text(encoding="utf-8"))
        report = prepare(records, dt.datetime.now(ZoneInfo("Asia/Tokyo")).date())
        with args.out.open("x", encoding="utf-8") as result:
            json.dump(report, result, ensure_ascii=False, indent=2)
            result.write("\n")
    except (OSError, ValueError) as err:
        parser.exit(2, f"下書き作成に失敗：{err}\n")
    print(f"下書き {len(report['drafts'])}件、保留 {len(report['held'])}件、"
          f"重複除外 {report['duplicate_rows']}件。公開はしていません。")


if __name__ == "__main__":
    main()
