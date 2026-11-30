import unittest

from app.utils.text_splitter import split_text
from app.utils.tokenizer import tokenize


class TextTests(unittest.TestCase):
    def test_overlap_zero_and_boundaries(self):
        self.assertEqual(split_text("abcdefghij", 4, 0), ["abcd", "efgh", "ij"])
        self.assertEqual(split_text("", 4, 0), [])
        with self.assertRaises(ValueError):
            split_text("a", 4, 4)
        text = "研究方法。" * 100
        chunks = split_text(text, 80, 10)
        self.assertTrue(all(0 < len(c) <= 80 for c in chunks))
        self.assertIn("研究", tokenize(text))


if __name__ == "__main__":
    unittest.main()
