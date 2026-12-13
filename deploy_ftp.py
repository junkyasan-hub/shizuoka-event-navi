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
STATIC_IMAGES = (*ILLUSTRATIONS, OG_IMAGE)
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
    pages = {}
    for name in names:
        path = dist / name
        if path.is_symlink() or not path.is_file():
            raise ValueError("Missing generated static page")
        content = path.read_bytes()
        if name in ILLUSTRATIONS:
            if not (len(content) > 16 and content[:4] == b"RIFF" and content[8:12] == b"WEBP"):
                raise ValueError("Expected a non-empty WebP illustration")
        elif name == OG_IMAGE:
            if not (len(content) > 16 and content.startswith(b"\xff\xd8\xff") and content.endswith(b"\xff\xd9")):
                raise ValueError("Expected a non-empty JPEG share image")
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


def deploy(ftp, pages):
    hashes = {name: digest(content) for name, content in pages.items()}
    old = remote_manifest(ftp)
    changed = [name for name in pages if old.get(name) != hashes[name]]
    if not changed:
        print("Generated pages already match the last successful release.")
        return
    # Upload and read back every changed file before replacing public files.
    # Publish detail pages before the index. Never delete old public URLs.
    suffix = uuid.uuid4().hex
    staged = {}
    try:
        for final in sorted(changed, key=lambda name: (name not in STATIC_IMAGES, name == "index.html", name)):
            temp = f"{final}.upload-{suffix}"
            staged[final] = temp
            ftp.storbinary(f"STOR {temp}", io.BytesIO(pages[final]))
            seen = hashlib.sha256()
            ftp.retrbinary(f"RETR {temp}", seen.update)
            if seen.hexdigest() != hashes[final]:
                raise ValueError("Staged page failed byte verification")
        # Invalidate the former manifest before replacing any page. If a rename
        # fails mid-release the next run must not trust the old release state.
        if old:
            ftp.delete(MANIFEST)
        for final, temp in staged.items():
            ftp.rename(temp, final)
        staged.clear()
        mtemp = f"{MANIFEST}.upload-{suffix}"
        staged[MANIFEST] = mtemp
        ftp.storbinary(f"STOR {mtemp}", io.BytesIO(json.dumps(hashes, sort_keys=True).encode()))
        ftp.rename(mtemp, MANIFEST)
        print(f"Published and verified {len(changed)} changed static pages.")
    finally:
        for temp in staged.values():
            try:
                ftp.delete(temp)
            except (ftplib.Error, OSError):
                pass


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
