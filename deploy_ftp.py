"""Publish generated static pages over explicit FTPS; no unencrypted fallback."""
import ftplib
import hashlib
import io
import json
import os
from pathlib import Path
import re
import ssl
import sys
import uuid

MANIFEST = "event-deploy-sha256.json"
from event_illustrations import GENRES

ILLUSTRATIONS = tuple(f"genre-{genre}.webp" for genre in GENRES)
OG_IMAGE = "shizuoka-event-og.jpg"
HERO_IMAGE = "shizuoka-header.webp"
STATIC_IMAGES = (*ILLUSTRATIONS, OG_IMAGE, HERO_IMAGE)
GUIDE_PAGES = (
    "mishima-hatsumode-2027.html",
    "kunozan-hatsumode-2027.html",
    "okuni-hatsumode-2027.html",
)
SITEMAP = "sitemap.xml"
EVENT = re.compile(r"[0-9]+\.html")
HOST = re.compile(r"sv[0-9]+\.star\.ne\.jp", re.IGNORECASE)


def release_files(dist):
    names = ["index.html", "manual-editor.html"]
    events = dist / "events"
    if dist.is_symlink() or events.is_symlink() or not events.is_dir():
        raise ValueError("Missing generated events directory")
    for path in sorted(events.iterdir()):
        if path.is_symlink() or not path.is_file() or not EVENT.fullmatch(path.name):
            raise ValueError("Unexpected generated event path")
        names.append(f"events/{path.name}")
    if len(names) == 2:
        raise ValueError("No generated event pages")
    for illustration in STATIC_IMAGES:
        asset = dist / illustration
        if asset.exists() or asset.is_symlink():
            names.insert(0, illustration)
    for guide in GUIDE_PAGES:
        asset = dist / guide
        if asset.exists() or asset.is_symlink():
            names.append(guide)
    sitemap = dist / SITEMAP
    if sitemap.exists() or sitemap.is_symlink():
        names.append(SITEMAP)
    pages = {}
    for name in names:
        path = dist / name
        if path.is_symlink() or not path.is_file():
            raise ValueError("Missing generated static page")
        content = path.read_bytes()
        if name in ILLUSTRATIONS or name == HERO_IMAGE:
            if not (len(content) > 16 and content[:4] == b"RIFF" and content[8:12] == b"WEBP"):
                raise ValueError("Expected a non-empty WebP illustration")
        elif name == OG_IMAGE:
            if not (len(content) > 16 and content.startswith(b"\xff\xd8\xff") and content.endswith(b"\xff\xd9")):
                raise ValueError("Expected a non-empty JPEG share image")
        elif name == SITEMAP:
            if not (content.lstrip().startswith(b"<?xml") and b"<urlset" in content):
                raise ValueError("Expected a non-empty XML sitemap")
        elif not content.lstrip().lower().startswith(b"<!doctype html"):
            raise ValueError("Expected a non-empty generated HTML page")
        pages[name] = content
    return pages


def digest(data):
    return hashlib.sha256(data).hexdigest()


def remote_manifest(ftp):
    data = bytearray()

    def receive(chunk):
        if len(data) + len(chunk) > 1024 * 1024:
            raise ValueError("Remote deployment manifest exceeds size limit")
        data.extend(chunk)
    try:
        ftp.retrbinary(f"RETR {MANIFEST}", receive)
    except ftplib.error_perm as exc:
        if str(exc).startswith("550"):
            return {}
        raise
    try:
        parsed = json.loads(data)
    except (ValueError, UnicodeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _write_manifest(ftp, hashes, suffix):
    temp = f"{MANIFEST}.upload-{suffix}"
    ftp.storbinary(f"STOR {temp}", io.BytesIO(json.dumps(hashes, sort_keys=True).encode()))
    ftp.rename(temp, MANIFEST)


def deploy(ftp, pages):
    hashes = {name: digest(content) for name, content in pages.items()}
    old = remote_manifest(ftp)
    # Publish guide pages and then the index first: the index links to the
    # guide, so the guide must land before (or with) the index, and the
    # index is the page search engines read for the site name. Neither may
    # wait behind hundreds of detail pages.
    def publish_order(name):
        if name == HERO_IMAGE:
            return (-1, name)
        if name in GUIDE_PAGES:
            return (0, name)
        if name in ("index.html", SITEMAP):
            return (1, name)
        if name in STATIC_IMAGES:
            return (2, name)
        return (3, name)
    changed = sorted(
        (name for name in pages if old.get(name) != hashes[name]),
        key=publish_order,
    )
    if not changed:
        print("Generated pages already match the last successful release.")
        return
    # Publish in batches and record each batch in the manifest as soon as
    # it lands. The daily job has a hard time limit; if it is cut off
    # mid-release, the next run resumes from the manifest instead of
    # re-uploading every page and never reaching the index.
    published = {name: old[name] for name in pages if name in old}
    suffix = uuid.uuid4().hex
    done = 0
    # Guide pages and the index go out in the first small batch, renamed
    # guide-first. Staging a whole batch before any rename would still
    # leave the old index in place if the job is cut off while the first
    # batch uploads, which is how the top page stayed stale even though it
    # was first in the upload order; keeping this batch tiny avoids that
    # while never publishing an index that links to a missing guide.
    batches = []
    leading = [name for name in changed if name in GUIDE_PAGES or name in {HERO_IMAGE, "index.html", SITEMAP}]
    rest = [name for name in changed if name not in leading]
    if leading:
        batches.append(leading)
    batches.extend(rest[start:start + 40] for start in range(0, len(rest), 40))
    for batch in batches:
        staged = {}
        try:
            for final in batch:
                temp = f"{final}.upload-{suffix}"
                staged[final] = temp
                ftp.storbinary(f"STOR {temp}", io.BytesIO(pages[final]))
                # Verify by size instead of downloading every page back;
                # the read-back doubled the transfers and the release
                # could not finish inside the job time limit.
                size = ftp.size(temp)
                if size is None:
                    seen = hashlib.sha256()
                    ftp.retrbinary(f"RETR {temp}", seen.update)
                    if seen.hexdigest() != hashes[final]:
                        raise ValueError("Staged page failed byte verification")
                elif size != len(pages[final]):
                    raise ValueError("Staged page failed size verification")
            for final, temp in staged.items():
                ftp.rename(temp, final)
                published[final] = hashes[final]
            staged.clear()
            _write_manifest(ftp, published, suffix)
            done += len(batch)
        finally:
            for temp in staged.values():
                try:
                    ftp.delete(temp)
                except (ftplib.Error, OSError):
                    pass
    print(f"Published and verified {done} changed static pages.")

def main():
    host = os.environ.get("EVENT_FTPS_HOST", "").strip()
    user = os.environ.get("EVENT_FTPS_USER", "").strip()
    password = os.environ.get("EVENT_FTPS_PASSWORD", "")
    if not HOST.fullmatch(host) or not user or not password:
        print("Configure the site-specific EVENT_FTPS_HOST, EVENT_FTPS_USER and EVENT_FTPS_PASSWORD secrets.", file=sys.stderr)
        return 1
    phase = "static-page validation"
    try:
        pages = release_files(Path("dist"))
        context = ssl.create_default_context()
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        phase = "authenticated, encrypted connection"
        with ftplib.FTP_TLS(context=context, timeout=15) as ftp:
            ftp.connect(host, 21)
            ftp.login(user, password)
            ftp.prot_p()
            ftp.set_pasv(True)
            # This dedicated account is scoped to the site's document root.
            # The existing events directory must be visible before any upload.
            ftp.cwd("/")
            ftp.cwd("events")
            ftp.cwd("/")
            # Reject a differently scoped account even when it also has events/.
            found = bytearray()
            def inspect_index(chunk):
                if len(found) + len(chunk) > 4 * 1024 * 1024:
                    raise ValueError("Existing index is unexpectedly large")
                found.extend(chunk)
            ftp.retrbinary("RETR index.html", inspect_index)
            if "静岡お出かけナビ".encode() not in found:
                raise ValueError("Existing index does not identify the target site")
            phase = "static-page upload and verification"
            if sys.argv[1:] == ["--check-connection"]:
                marker = "ftps-check-" + uuid.uuid4().hex
                renamed = marker + ".verified"
                try:
                    ftp.storbinary(f"STOR {marker}", io.BytesIO(b"FTPS deployment check"))
                    received = bytearray()
                    ftp.retrbinary(f"RETR {marker}", received.extend)
                    if received != b"FTPS deployment check":
                        raise ValueError("Connection check failed byte verification")
                    ftp.rename(marker, renamed)
                    ftp.delete(renamed)
                finally:
                    for temporary in (marker, renamed):
                        try:
                            ftp.delete(temporary)
                        except (ftplib.Error, OSError):
                            pass
                print("FTPS write, readback and rename verified. Public pages unchanged.")
            elif not sys.argv[1:]:
                deploy(ftp, pages)
            else:
                raise ValueError("Unknown deployment option")
    except (ftplib.Error, OSError, ValueError) as exc:
        print(f"Deployment did not finish during {phase} ({type(exc).__name__}).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
