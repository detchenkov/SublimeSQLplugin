"""Opt-in only. Run on Windows x64 with Python 3.14."""
import json
import os
from pathlib import Path
import queue
import time
import unittest
from uuid import uuid4

from package.core.controller import Controller
from package.core.profiles import validate_profile
from package.core.request import build_request


@unittest.skipUnless(os.environ.get("SUBLIME_SQL_LIVE") == "TEST_ONLY" and
                     os.environ.get("SUBLIME_SQL_PROFILE_FILE"), "No explicit live test target")
class LiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(os.environ["SUBLIME_SQL_PROFILE_FILE"])
        cls.profile = validate_profile(json.loads(path.read_text(encoding="utf-8-sig")))
        if cls.profile["environment"] not in {"dev", "development", "test", "qa", "staging", "local"}:
            raise unittest.SkipTest("Integration tests require a designated test environment")

    def query(self, sql, status="ok", cancel=False, timeout=30):
        req = build_request(uuid4().hex, self.profile, sql, [(0, 0)])
        req["limits"]["querySeconds"] = timeout
        ui = queue.Queue()
        c = Controller(ui.put)
        self.addCleanup(c.shutdown)
        events = []
        c.start(1, req, events.append)
        if cancel:
            deadline = time.monotonic() + 1
            while time.monotonic() < deadline:
                try:
                    ui.get(timeout=max(0, deadline - time.monotonic()))()
                except queue.Empty:
                    break
                self.assertTrue(c.active(1), "The query ended before cancellation")
            c.cancel(1)
        while c.active(1):
            ui.get(timeout=req["limits"]["wallSeconds"] + 5)()
        self.assertEqual(events[-1]["status"], status)
        return events

    def test_target(self):
        events = self.query("SELECT DB_NAME(); SELECT N'café' AS label, N'' AS label, NULL AS missing, N'NULL' AS literal;")
        rows = [e["values"][0] for e in events if e["type"] == "rows"]
        self.assertTrue(rows[0][0] == self.profile["database"], "Unexpected database")
        self.assertEqual(rows[1], ["café", "", None, "NULL"])
        self.assertEqual([e["names"] for e in events if e["type"] == "columns"][1][:2], ["label", "label"])

    def test_temporary_table(self):
        events = self.query("CREATE TABLE #probe(n int); INSERT INTO #probe VALUES(42);\nGO\nSELECT n FROM #probe;")
        self.assertTrue(any(e.get("values") == [["42"]] for e in events))
        self.query("SELECT n FROM #probe;", "error")

    def test_error(self):
        events = self.query("SELECT 1;\nGO\nTHROW 50000, 'Expected test failure', 1;\nGO\nSELECT 3;", "error")
        self.assertEqual([e["batch"] for e in events if e["type"] == "error"], [2])
        self.assertTrue(any(e.get("values") == [["1"]] for e in events))
        self.assertFalse(any(e.get("batch") == 3 for e in events))

    def test_cancel(self):
        sql = "WAITFOR DELAY '00:00:10'; SELECT 1;"
        self.query(sql, "cancelled", cancel=True)
        self.query("SELECT 1;")
        events = self.query(sql, "error", timeout=1)
        self.assertTrue(any(e.get("sqlstate") in ("HYT00", "HYT01") for e in events))
