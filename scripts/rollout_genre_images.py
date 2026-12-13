"""Apply display-only illustration updates to existing, publicly listed details.

Uses the established FTPS deployment. Downloads and backs up each live original,
stages and verifies each new file, and checks for concurrent changes before rename.
No index, event facts, listing eligibility, admin files or other sites are modified.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from html import unescape
from io import BytesIO
import ftplib
import json
import os
from pathlib import Path
import re
import ssl
import sys
from urllib.request import Request, urlopen
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from deploy_ftp import HOST  # noqa: E402
from event_illustrations import GENRES, genre_asset  # noqa: E402

SITE = "https://event.very-good.biz/"
WINDOWS_ROOT = "/very-good.biz/public_html/event.very-good.biz"
ASSETS = tuple(f"genre-{g}.webp" for g in GENRES)
HERO = re.compile(r'(<img src=")([^"]+)(" alt="案内用イラスト（現地写真ではありません）" class="w-full h-full object-cover [^"]*">)')
META = re.compile(r'(<meta (?:property="og:image"|name="twitter:image") content=")[^"]*(">)')
CAPTION = '<span class="absolute bottom-3 right-3 rounded-md bg-slate-900/90 px-2.5 py-1 text-xs font-medium text-white">画像はイメージです</span>'
HEADER_MARKER = "            </div>\n\n            <!-- Header Info -->"


def image_only(data, title):
    page = data.decode("utf-8")
    if re.search(r'<meta\s+name="robots"\s+content="[^"]*noindex', page, re.I):
        return data, "held"
    hero = HERO.search(page)
    if not hero:
        if '案内用イラスト（現地写真ではありません）' in page:
            raise ValueError("Unrecognized illustration marker")
        return data, "individual"
    source = hero[2]
    if not (source.startswith("data:image/svg+xml,") or source in {"../" + p for p in ASSETS}):
        return data, "individual"
    # Only act on the known former neutral image or our own prior illustration.
    if source.startswith("data:") and not all(s in source for s in ("%23e9f1e9", "%23b6cec0", "%23dbc99c")):
        return data, "individual"
    labels = [unescape(label.strip()) for label in re.findall(r'#([^<>\r\n]+)</span>', page)]
    which = genre_asset(title, " ".join(labels))
    if page.count(HEADER_MARKER) != 1 or len(META.findall(page)) != 2:
        raise ValueError("Unexpected details template")
    page = page[:hero.start(2)] + "../" + which + page[hero.end(2):]
    page = META.sub(lambda m: m[1] + SITE + which + m[2], page)
    if CAPTION not in page:
        page = page.replace(HEADER_MARKER, "                " + CAPTION + "\n" + HEADER_MARKER, 1)
    return page.encode("utf-8"), which


def listed(index_bytes):
    txt = index_bytes.decode("utf-8")
    if "静岡お出かけナビ" not in txt or 'id="eventsGrid"' not in txt:
        raise ValueError("Wrong production index")
    pairs = re.findall(r'<h3><a href="events/(\d+)\.html">([^<]+)</a></h3>', txt)
    entries = {f"events/{idx}.html": unescape(title) for idx, title in pairs}
    if len(entries) != len(pairs) or not 0 < len(entries) <= 1000:
        raise ValueError("Unexpected published detail count")
    return entries


def get(ftp, path, missing=False):
    data = bytearray()
    def append(chunk):
        data.extend(chunk)
        if len(data) > 5_000_000:
            raise ValueError("Unexpected size")
    try:
        ftp.retrbinary("RETR " + path, append)
        return bytes(data)
    except ftplib.error_perm as e:
        if missing and str(e).startswith("550"):
            return None
        raise


def http(path, nonce):
    with urlopen(Request(SITE + path + "?imgrev=" + nonce,
                         headers={"User-Agent": "Site publication verification"}), timeout=15) as r:
        if r.status != 200 or not r.url.startswith(SITE):
            raise ValueError("Unexpected public result")
        return r.read(5_000_001)


class Publisher:
    def __init__(self, backup, scoped):
        self.backup = backup
        self.scoped = scoped
        self.tag = uuid4().hex
        self.ssl = ssl.create_default_context()
        self.ssl.minimum_version = ssl.TLSVersion.TLSv1_2
        prefix = "EVENT_FTPS_" if scoped else "FTP_"
        self.host = os.environ[prefix + "HOST"]
        self.user = os.environ[prefix + "USER"]
        self.password = os.environ[prefix + "PASSWORD"]
        if not HOST.fullmatch(self.host) or not self.user or not self.password:
            raise ValueError("Invalid site deployment configuration")

    @contextmanager
    def connection(self):
        with ftplib.FTP_TLS(context=self.ssl, timeout=20) as ftp:
            ftp.connect(self.host, 21)
            ftp.login(self.user, self.password)
            ftp.prot_p()
            if not self.scoped:
                ftp.cwd(WINDOWS_ROOT)
            yield ftp

    def put(self, ftp, name, before, after):
        tmp = f"{name}.upload-{self.tag}"
        done = False
        try:
            if before is not None:
                save = self.backup / name
                save.parent.mkdir(exist_ok=True, parents=True)
                with save.open("xb") as f:
                    f.write(before)
            ftp.storbinary("STOR " + tmp, BytesIO(after))
            if get(ftp, tmp) != after:
                raise ValueError("Staged bytes differ")
            if get(ftp, name, missing=before is None) != before:
                raise ValueError("Concurrent file change")
            ftp.rename(tmp, name)
            done = True
        finally:
            if not done:
                try:
                    ftp.delete(tmp)
                except (ftplib.Error, OSError):
                    pass

    def group(self, pairs, expected_index):
        results = []
        with self.connection() as ftp:
            if get(ftp, "index.html") != expected_index:
                raise ValueError("Production list changed during startup")
            for name, title in pairs:
                try:
                    before = get(ftp, name)
                    after, which = image_only(before, title)
                    if before != after:
                        self.put(ftp, name, before, after)
                        results.append((name, "published:" + which))
                    else:
                        results.append((name, which if which in ("held", "individual") else "already:" + which))
                except (ValueError, OSError, ftplib.Error) as e:
                    results.append((name, "failed:" + type(e).__name__))
                if len(results) % 25 == 0:
                    print("batch progress", len(results), "/", len(pairs), flush=True)
        return results

    def run(self, resume_from=None):
        with self.connection() as ftp:
            baseline = get(ftp, "index.html")
            if baseline != http("", self.tag):
                raise ValueError("FTPS and public index differ")
            entries = listed(baseline)
            print("Live detail pages:", len(entries), flush=True)
            # A prior successful full-release manifest deserves separate review,
            # rather than triggering an unexpected full upload by invalidating it.
            if get(ftp, "event-deploy-sha256.json", missing=True):
                raise ValueError("Existing deployment manifest needs review")
            for asset in ASSETS:
                content = (Path("dist") / asset).read_bytes()
                if content[:4] != b"RIFF" or content[8:12] != b"WEBP":
                    raise ValueError("Expected WebP")
                prior = get(ftp, asset, missing=True)
                if prior != content:
                    if prior is not None:
                        raise ValueError("Asset path already has different bytes")
                    self.put(ftp, asset, prior, content)
                if http(asset, self.tag) != content:
                    raise ValueError("Public asset bytes differ")
            print("All illustration assets available over HTTPS", flush=True)
        failed_before = None
        if resume_from:
            previous = json.loads(resume_from.read_text(encoding="utf-8"))
            failed_before = set(previous["failed"])
            if not failed_before <= entries.keys():
                raise ValueError("Prior retry targets no longer match the current list")
        pairs = [(name, title) for name, title in entries.items()
                 if failed_before is None or name in failed_before]
        print("Target pages for this run:", len(pairs), flush=True)
        # Rotate connections before the server resets a long-running FTPS session.
        batches = [pairs[i:i+15] for i in range(0, len(pairs), 15)]
        with ThreadPoolExecutor(max_workers=3) as pool:
            work = [pool.submit(self.group, batch, baseline) for batch in batches]
            results = []
            for n, future in enumerate(work, 1):
                results.extend(future.result())
                if n % 3 == 0 or n == len(work):
                    print("Verified FTPS processing:", len(results), "/", len(pairs), flush=True)
        breakdown = Counter(value for _, value in results)
        # One public HTTPS sample per used illustration, plus an unchanged index.
        verified = []
        for value in sorted(breakdown):
            if value.startswith(("published:", "already:")):
                name = next(name for name, state in results if state == value)
                page = http(name, self.tag)
                asset = value.split(":", 1)[1]
                if f'src="../{asset}"'.encode() not in page or '画像はイメージです'.encode() not in page:
                    raise ValueError("Public illustration sample mismatch: " + name)
                verified.append(name)
        if baseline != http("", self.tag):
            raise ValueError("Production index changed during work")
        report = {"total": len(pairs), "breakdown": breakdown, "verified_https": verified,
                  "failed": [name for name, state in results if state.startswith("failed:")]}
        (self.backup / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False), flush=True)
        return bool(report["failed"])


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--backup", type=Path)
    p.add_argument("--local-only", action="store_true")
    p.add_argument("--scoped", action="store_true")
    p.add_argument("--resume-from", type=Path)
    args = p.parse_args()
    if args.local_only:
        root = Path("dist")
        entries = listed((root / "index.html").read_bytes())
        count = 0
        for name, title in entries.items():
            path = root / name
            before = path.read_bytes()
            after, _ = image_only(before, title)
            if after != before:
                path.write_bytes(after)
                count += 1
        print(f"Updated {count} generated detail pages; no deployment")
        return 0
    if args.backup is None:
        p.error("--backup is required for live deployment")
    args.backup.mkdir(parents=True, exist_ok=False)
    try:
        return Publisher(args.backup, args.scoped).run(args.resume_from)
    except (ValueError, KeyError, ftplib.Error, OSError) as e:
        # Avoid printing external FTPS replies, which may contain account details.
        msg = str(e) if type(e) is ValueError else type(e).__name__
        print("Stopped:", msg, file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
