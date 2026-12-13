from pathlib import Path
import unittest

from event_illustrations import genre_asset
from scripts.rollout_genre_images import image_only


class IllustrationTest(unittest.TestCase):
    def test_conservative_classification(self):
        cases = [
            ("白なまいにち11", "マルシェ", "marche"),
            ("コロッケフェスティバル", "グルメ", "croquette"),
            ("展覧会", "", "exhibition"),
            ("バドミントン教室", "スポーツ", "exercise"),
            ("オレンジビーチマラソン", "", "sports"),
            ("コンサート", "", "music"),
            ("折り紙教室", "", "craft"),
            ("休日検診", "イベント", "general"),
            ("冬フェスタ", "", "general"),
        ]
        for title, tags, key in cases:
            self.assertEqual(genre_asset(title, tags), f"genre-{key}.webp")

    def test_pilot_illustration_stays_and_individual_photo_is_untouched(self):
        html = Path("dist/events/1698.html").read_bytes()
        self.assertEqual(image_only(html, "anmmer marche")[0], html)
        photo = b'<img src="licensed.webp" alt="Individual photo">'
        self.assertEqual(image_only(photo, "anmmer marche"), (photo, "individual"))
        held = b'<meta name="robots" content="noindex"><p>Held</p>'
        self.assertEqual(image_only(held, "anmmer marche"), (held, "held"))
