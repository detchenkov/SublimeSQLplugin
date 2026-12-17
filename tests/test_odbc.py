import unittest
from unittest.mock import Mock, call

from package.core.request import build_request
from package.worker.odbc_runner import execute
from tests.test_profiles import PROFILE


class Execution(unittest.TestCase):
    def setUp(self):
        self.request = build_request("a", PROFILE, "one\nGO\ntwo\nGO\nthree", [(0, 0)])
        self.factory = Mock()
        self.conn = self.factory.return_value
        self.cursor = self.conn.cursor.return_value
        self.cursor.messages = []
        self.cursor.description = [("n",)]
        self.cursor.rowcount = 3
        self.events = []

    def run_query(self):
        return execute(self.request, self.factory,
                       lambda kind, **kw: self.events.append(dict(type=kind, **kw)))

    def test_sets_and_count(self):
        def advance():
            self.cursor.description = None if self.cursor.nextset.call_count >= 2 else [("n",)]
            return self.cursor.nextset.call_count == 1
        self.cursor.nextset.side_effect = advance
        self.cursor.fetchmany.side_effect = [[(1,)], [], [(2,)], []]
        self.assertEqual(self.run_query(), ("ok", 2, False))
        self.assertEqual([e["type"] for e in self.events],
                         ["columns", "rows", "columns", "rows", "count", "count"])
        self.assertEqual(self.cursor.execute.call_args_list, [call("one\n"), call("two\n"), call("three")])
        self.assertEqual(self.conn.timeout, 30)
        self.factory.assert_called_once()
        self.cursor.close.assert_called_once()
        self.conn.close.assert_called_once()

    def test_partial(self):
        self.cursor.execute.side_effect = [None, Exception("42000", "password=TEST_SECRET")]
        self.cursor.nextset.return_value = False
        self.cursor.fetchmany.side_effect = [[(1,)], []]
        self.assertEqual(self.run_query(), ("error", 1, False))
        self.assertEqual(self.events[-1]["batch"], 2)
        self.assertIn("1 completed", self.events[-1]["text"])
        self.assertNotIn("TEST_SECRET", str(self.events))
        self.assertEqual(self.cursor.execute.call_count, 2)
        self.conn.close.assert_called_once()
        self.cursor.close.assert_called_once()

    def test_login(self):
        self.factory.side_effect = Exception("08001", "TEST_SECRET")
        self.assertEqual(self.run_query(), ("error", 0, False))
        self.factory.assert_called_once()
        self.assertNotIn("TEST_SECRET", str(self.events))
        self.assertIn("login", self.events[0]["text"].lower())

    def test_native_login_diagnostics(self):
        for state, codes, expected in [
                ("28000", "(18456) (SQLDriverConnect); [42000] database (4060)", "4060"),
                ("28000", "(18456) (SQLDriverConnect)", "18456"),
                ("28000", "(4064)", "4064"),
                ("08001", "(-2146893019)", "certificate chain")]:
            with self.subTest(codes=codes):
                self.factory.side_effect = Exception(state, "TEST_SECRET " + codes)
                self.run_query()
                error = self.events[-1]
                self.assertEqual(error["sqlstate"], state)
                self.assertIn(expected, error["text"])
                self.assertNotIn("TEST_SECRET", str(error))
