import unittest

from package.core.grid import Grid


class GridTests(unittest.TestCase):
    def test_alignment_and_details(self):
        grid = Grid("Target\n\n")
        text = grid.header + grid.feed(dict(type="columns", batch=1, set=1, names=["x", "x", "last"]))
        value = "中文" * 100 + "\r\nnext\rline"
        for row in [[value, None, ""], ["short", "NULL", "end"]]:
            text += grid.feed(dict(type="rows", values=[row]))
        rows = text.splitlines()
        first = grid.first_row
        self.assertIn("…", rows[first])
        self.assertIn("end", rows[first+1])
        self.assertIn(value.replace("\r\n", "\n").replace("\r", "\n"), grid.details(first))
        self.assertIn('"NULL"', grid.details(first+1))
        self.assertIn('""', grid.details(first))
        self.assertIsNone(grid.details(0))
        self.assertEqual(grid.displayed, 2)

    def test_empty_and_multiple_sets(self):
        grid = Grid("")
        text = ""
        for n in (1, 2):
            text += grid.feed(dict(type="columns", batch=1, set=n, names=["value"]))
        text += grid.feed(dict(type="rows", values=[["actual"]]))
        self.assertIn("Result 1", text)
        self.assertIn("Result 2", text)
        self.assertIn("actual", grid.details(text.splitlines().index("actual")))

    def test_budget(self):
        grid = Grid("Test\n", budget=1024)
        text = grid.header + grid.feed(dict(type="columns", batch=1, set=1, names=["c", "d"]))
        text += grid.feed(dict(type="rows", values=[["a", "b"]] * 200))
        text += grid.feed(dict(type="done", status="ok", displayed=200, elapsedMs=1, truncated=False))
        self.assertLessEqual(len(text.encode()), 1024)
        self.assertIn("Output truncated", text)
        self.assertIn(f"{grid.displayed} row(s)", text)
        self.assertLess(grid.displayed, 200)
