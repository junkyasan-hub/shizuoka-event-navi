import ast
import re
import unittest
from pathlib import Path


def load_parse_fee():
    source = Path(__file__).resolve().parent.parent.joinpath("generate_site.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "parse_fee":
            namespace = {"re": re}
            exec(compile(ast.Module(body=[node], type_ignores=[]), "generate_site.py", "exec"), namespace)
            return namespace["parse_fee"]
    raise AssertionError("parse_fee not found")


class ParseFeeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.parse_fee = staticmethod(load_parse_fee())

    def test_amounts(self):
        cases = [
            ("300円", 300),
            ("大人600円 小学生300円 未就学児無料", 300),
            ("中学生以下無料 一般1,000円", 1000),
            ("¥1,500", 1500),
            ("￥ 800", 800),
            ("300円 ポールレンタル別途200円", 200),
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


if __name__ == "__main__":
    unittest.main()
