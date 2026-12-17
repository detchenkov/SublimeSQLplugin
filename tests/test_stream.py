from datetime import date
from decimal import Decimal
import unittest
from unittest.mock import Mock

from package.core.protocol import encode
from package.core.request import LIMITS
from package.core.results import render
from package.worker.stream import Budget, stream_result, WideRow


class Stream(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.budget = Budget(LIMITS, "a")

    def emit(self, kind, **kw):
        event = dict(v=1, id="a", type=kind, **kw)
        encode(event)
        self.events.append(event)

    def send(self, rows, index=1):
        cursor = Mock()
        cursor.description = [("dup",)] * len(rows[0])
        cursor.fetchmany.side_effect = [rows[i:i+50] for i in range(0, len(rows), 50)] + [[]]
        stream_result(cursor, 1, index, self.budget, self.emit)
        self.assertEqual(cursor.fetchmany.call_count, (len(rows)+49)//50 + 1)
        cursor.fetchmany.assert_called_with(50)

    def test_cells(self):
        self.send([(None, "", "NULL", b"secret", date(2026, 1, 2), Decimal("1.2300"), "a\tb\nc")])
        self.assertIn("dup\tdup", render(self.events[0]))
        self.assertEqual(render(self.events[1]), 'NULL\t""\t"NULL"\t<6 bytes>\t2026-01-02\t1.2300\ta\\tb\\nc\n')

    def test_global_rows(self):
        self.send([(1,)] * 550)
        self.send([(2,)] * 451, 2)
        self.assertEqual(self.budget.displayed, 1000)
        self.assertTrue(self.budget.truncated)
        self.assertEqual(sum(len(e.get("values", [])) for e in self.events), 1000)

    def test_bytes(self):
        self.budget = Budget(LIMITS | {"bytes": 1024}, "a")
        for i in range(100):
            self.send([("🌊" * 50,)], i+1)
            self.budget.send(self.emit, "message", batch=1, text="x"*70)
        self.assertTrue(self.budget.truncated)
        done = dict(type="done", status="ok", displayed=self.budget.displayed,
                    truncated=True, elapsedMs=10)
        output = "target\n" + "".join(map(render, self.events)) + render(done)
        self.assertLessEqual(len(output.encode()), 1024)
        self.assertIn("omitted", output)

    def test_emoji_chunks(self):
        self.send([("🌊" * 5000,)] * 50)
        self.assertTrue(self.budget.truncated)
        self.assertGreater(len(self.events), 2)
        self.assertEqual(self.budget.displayed, 50)
        self.assertEqual(self.events[1]["values"][0][0], "🌊" * 4095 + "…")

    def test_single_wide_row(self):
        with self.assertRaisesRegex(WideRow, "256 KiB"):
            self.send([("🌊" * 4096,) * 20])

    def test_limit_after_escaping(self):
        self.send([("\t" * 4096,)])
        self.assertLessEqual(len(render(self.events[1]).rstrip("\n")), 4096)
        self.assertTrue(self.budget.truncated)
        self.assertTrue(render(self.events[1]).endswith("…\n"))
