import unittest

from generate_site import parse_fee


class ParseFeeTest(unittest.TestCase):
    parse_fee = staticmethod(parse_fee)

    def test_amounts(self):
        cases = [
            ("300円", 300),
            ("大人600円 小学生300円 未就学児無料", 300),
            ("中学生以下無料 一般1,000円", 1000),
            ("¥1,500", 1500),
            ("￥ 800", 800),
            ("300円 ポールレンタル別途200円", 300),
            ("3600円 材料費3,500円+保険料100円", 3600),
            ("1,100円 当日現金払い パドル無料レンタルあり", 1100),
            ("通常入園料：一般300円（中学生以下無料）", 300),
            ("観覧料 大人1.100円、高校生550円", 550),
            ("300〜500円", 300),
            ("大人600円、小学生500円", 500),
            ("５００円", 500),
        ]
        for fee, expected in cases:
            self.assertEqual(self.parse_fee(fee), expected, fee)

    def test_free_and_unknown(self):
        self.assertEqual(self.parse_fee("無料"), 0)
        self.assertEqual(self.parse_fee("入場無料"), 0)
        self.assertEqual(self.parse_fee("0円"), 0)
        self.assertIsNone(self.parse_fee("出典をご確認ください"))
        self.assertIsNone(self.parse_fee("入園料が必要です"))
        self.assertIsNone(self.parse_fee(""))
        self.assertIsNone(self.parse_fee(None))
        self.assertEqual(self.parse_fee("入場無料（駐車場500円）"), 0)
        self.assertIsNone(self.parse_fee("中学生以下無料"))
        self.assertIsNone(self.parse_fee("駐車料金500円"))
        self.assertIsNone(self.parse_fee("レンタル無料"))
        self.assertIsNone(self.parse_fee("参加費600円＋入園料300円"))
        self.assertIsNone(self.parse_fee("入場無料（入園料300円が別途必要）"))
        self.assertIsNone(self.parse_fee("受講料500円 ※別途入園料が必要"))
        self.assertIsNone(self.parse_fee("200円 別途、常設展入場料が必要【常設展入場料】大人600円"))


if __name__ == "__main__":
    unittest.main()
