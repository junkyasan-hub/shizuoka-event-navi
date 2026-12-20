import ftplib
import json
from pathlib import Path
import tempfile
import unittest

from deploy_ftp import MANIFEST, deploy, digest, release_files


class FakeFTPS:
    def __init__(self, state=None, corrupt=False):
        self.files = dict(state or {})
        self.corrupt = corrupt
        self.moves = []

    def retrbinary(self, cmd, callback):
        name = cmd[5:]
        if name not in self.files:
            raise ftplib.error_perm("550 File unavailable")
        callback(self.files[name])

    def storbinary(self, cmd, stream):
        name = cmd[5:]
        data = stream.read()
        self.files[name] = b"corrupt" if self.corrupt else data

    def size(self, name):
        return len(self.files[name]) if name in self.files else None

    def rename(self, src, dest):
        self.files[dest] = self.files.pop(src)
        self.moves.append(dest)

    def delete(self, name):
        if name not in self.files:
            raise ftplib.error_perm("550 File unavailable")
        del self.files[name]


class DeploymentTest(unittest.TestCase):
    def test_publication_order_manifest_and_unchanged(self):
        pages = {"index.html": b"index", "events/10.html": b"detail"}
        ftp = FakeFTPS({"existing.txt": b"untouched"})
        deploy(ftp, pages)
        # The index goes out in the first small batch, before detail pages.
        self.assertEqual(ftp.moves, ["index.html", MANIFEST, "events/10.html", MANIFEST])
        self.assertEqual(json.loads(ftp.files[MANIFEST]), {k: digest(v) for k, v in pages.items()})
        self.assertEqual(ftp.files["existing.txt"], b"untouched")
        ftp.moves.clear()
        deploy(ftp, pages)
        self.assertFalse(ftp.moves)

    def test_header_image_is_included_and_published_before_index(self):
        with tempfile.TemporaryDirectory() as d:
            dist = Path(d)
            (dist / "events").mkdir()
            for name in ("index.html", "manual-editor.html", "events/10.html"):
                (dist / name).write_text("<!DOCTYPE html>")
            (dist / "shizuoka-header.webp").write_bytes(b"RIFF1234WEBPpayload")
            pages = release_files(dist)
            ftp = FakeFTPS()
            deploy(ftp, pages)
            self.assertEqual(ftp.moves[:2], ["shizuoka-header.webp", "index.html"])

    def test_failed_verification_never_replaces_public_page(self):
        ftp = FakeFTPS({"index.html": b"old"}, corrupt=True)
        with self.assertRaises(ValueError):
            deploy(ftp, {"index.html": b"new"})
        self.assertEqual(ftp.files, {"index.html": b"old"})

    def test_guide_page_publishes_before_index(self):
        # The top page links to the guide, so the guide must be renamed
        # into place before the index that links to it.
        pages = {
            "index.html": b"index",
            "mishima-hatsumode-2027.html": b"guide",
            "events/10.html": b"detail",
        }
        ftp = FakeFTPS()
        deploy(ftp, pages)
        self.assertEqual(
            ftp.moves,
            ["mishima-hatsumode-2027.html", "index.html", MANIFEST,
             "events/10.html", MANIFEST],
        )

    def test_all_guides_publish_before_index(self):
        # Every guide in the New Year feature must land before the index
        # that links to all of them.
        pages = {
            "index.html": b"index",
            "mishima-hatsumode-2027.html": b"guide-m",
            "kunozan-hatsumode-2027.html": b"guide-k",
            "okuni-hatsumode-2027.html": b"guide-o",
            "events/10.html": b"detail",
        }
        ftp = FakeFTPS()
        deploy(ftp, pages)
        self.assertEqual(
            ftp.moves,
            ["kunozan-hatsumode-2027.html", "mishima-hatsumode-2027.html",
             "okuni-hatsumode-2027.html", "index.html", MANIFEST,
             "events/10.html", MANIFEST],
        )

    def test_narrow_static_path_allowlist(self):
        with tempfile.TemporaryDirectory() as d:
            dist = Path(d)
            (dist / "events").mkdir()
            for name in ("index.html", "manual-editor.html", "events/10.html", "unrelated.php"):
                (dist / name).write_text("<!DOCTYPE html>")
            self.assertEqual(set(release_files(dist)), {"index.html", "manual-editor.html", "events/10.html"})
            (dist / "mishima-hatsumode-2027.html").write_text("<!DOCTYPE html>")
            self.assertEqual(
                set(release_files(dist)),
                {"index.html", "manual-editor.html", "events/10.html",
                 "mishima-hatsumode-2027.html"},
            )
            (dist / "kunozan-hatsumode-2027.html").write_text("<!DOCTYPE html>")
            (dist / "okuni-hatsumode-2027.html").write_text("<!DOCTYPE html>")
            self.assertEqual(
                set(release_files(dist)),
                {"index.html", "manual-editor.html", "events/10.html",
                 "mishima-hatsumode-2027.html", "kunozan-hatsumode-2027.html",
                 "okuni-hatsumode-2027.html"},
            )
            (dist / "sitemap.xml").write_text(
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                "<url><loc>https://event.very-good.biz/</loc></url></urlset>"
            )
            self.assertEqual(
                set(release_files(dist)),
                {"index.html", "manual-editor.html", "events/10.html",
                 "mishima-hatsumode-2027.html", "kunozan-hatsumode-2027.html",
                 "okuni-hatsumode-2027.html", "sitemap.xml"},
            )
            (dist / "events" / "other.php").write_text("<?php")
            with self.assertRaises(ValueError):
                release_files(dist)

    def test_sitemap_must_be_xml_urlset(self):
        with tempfile.TemporaryDirectory() as d:
            dist = Path(d)
            (dist / "events").mkdir()
            for name in ("index.html", "manual-editor.html", "events/10.html"):
                (dist / name).write_text("<!DOCTYPE html>")
            (dist / "sitemap.xml").write_text("<!DOCTYPE html>")
            with self.assertRaises(ValueError):
                release_files(dist)

    def test_sitemap_publishes_with_index_before_details(self):
        # Search engines read the sitemap early in a release; it rides in
        # the same leading batch as the index, ahead of the detail pages.
        pages = {
            "index.html": b"index",
            "sitemap.xml": b"sitemap",
            "events/10.html": b"detail",
        }
        ftp = FakeFTPS()
        deploy(ftp, pages)
        self.assertEqual(
            ftp.moves,
            ["index.html", "sitemap.xml", MANIFEST,
             "events/10.html", MANIFEST],
        )
