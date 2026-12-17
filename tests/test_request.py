import unittest

from package.core.request import build_request, capture, preview

from tests.test_profiles import PROFILE


class RequestTests(unittest.TestCase):
    def test_caret(self):
        self.assertEqual(capture("🌊\nquery", [(2, 2)]), ("🌊\nquery", 1, "buffer"))

    def test_reversed(self):
        text = "a\nb\nc\né\nGO\n🌊\ntail"
        regions = [(text.index("tail"), 6)]
        self.assertEqual(capture(text, regions), ("é\nGO\n🌊\n", 4, "selection"))
        request = build_request("test", PROFILE, text, regions)
        self.assertEqual(request["batches"], [{"line": 4, "sql": "é\n"},
                                              {"line": 6, "sql": "🌊\n"}])
        label = preview(request, "selection")
        for value in ("LIVE", "sample", "Database", "selection", "4–6", "2 batches"):
            self.assertIn(value, label)

    def test_invalid_inputs(self):
        for text, regions in [(" \n", [(0, 0)]), ("x  ", [(1, 3)]), ("x", []),
                              ("x", [(0, 0), (1, 1)]), ("x", [(-1, 1)]),
                              ("x", [(1, 2)]), ("GO", [(0, 0)])]:
            with self.subTest(regions=regions), self.assertRaises(ValueError):
                build_request("test", PROFILE, text, regions)

    def test_explicit_target(self):
        for profile in (None, {}, {"environment": "production"}, dict(PROFILE, password="x")):
            with self.assertRaises(ValueError):
                build_request("test", profile, "x", [(0, 0)])
        self.assertIn("whole buffer", preview(build_request("x", PROFILE, "x", [(0, 0)]), "buffer"))
