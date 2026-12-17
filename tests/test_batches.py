import unittest

from package.core.batches import split_batches


class BatchTests(unittest.TestCase):
    def test_acceptance(self):
        for newline in ("\n", "\r\n"):
            for start in (1, 4):
                first = newline.join(["SELECT N'one", "GO", "two' AS [label];",
                                      "/* outer /* nested */", "GO", "*/", "SELECT 2 AS [GO];", ""])
                second = "SELECT 'it''s GO' AS [a]]b];" + newline
                script = first + "go -- boundary" + newline + second + "GO"
                self.assertEqual(split_batches(script, start),
                                 [{"line": start, "sql": first}, {"line": start+8, "sql": second}])

    def test_escaped_delimiters(self):
        for pair in ("''", '""', "[]"):
            sql = f"-- GO\nSELECT {pair[0]}a{pair[1]*2}\nGO\nb{pair[1]}\n"
            self.assertEqual(split_batches(sql, 1), [{"line": 1, "sql": sql}])

    def test_preserve_newlines(self):
        self.assertEqual(split_batches("GO\n  \nGO\n\nx", 4), [{"line": 7, "sql": "\nx"}])

    def test_invalid_tail_rejects_all(self):
        for tail in ("GO 2", "GO 0", "go;", "GO foo", "GO /*x*/", ":r file", ":setvar x y",
                     "!! cmd", "/*", "'x", '"x', "[x"):
            with self.subTest(tail=tail), self.assertRaises(ValueError):
                split_batches("SELECT 1\nGO\n  " + tail, 1)
