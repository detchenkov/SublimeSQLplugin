import unittest

from package.core.results import error_location, render


class Lifecycle(unittest.TestCase):
    def test_location(self):
        snap = dict(revision=1, current_revision=1, batches=[dict(line=4, sql="a\nb")])
        self.assertEqual(error_location(snap, dict(batch=1, line=2)), 5)
        for event in [dict(batch=1, line=3), dict(batch=2), dict(batch=1, procedure="proc", line=1)]:
            self.assertIsNone(error_location(snap, event))
        self.assertIsNone(error_location(snap | dict(current_revision=2), dict(batch=1, line=1)))

    def test_unknown_outcome(self):
        for status in ("timeout", "failed", "cancelled"):
            self.assertIn("unknown", render(dict(type="done", status=status, elapsedMs=12,
                                                 displayed=0, truncated=False)))
