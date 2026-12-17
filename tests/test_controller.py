import queue
import threading
import unittest
from unittest.mock import Mock, patch

from package.core.catalog import catalog_request
from package.core.controller import Controller
from tests.test_profiles import PROFILE
from tests.test_worker import query_request


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.ui = queue.Queue()
        self.events = []
        self.c = Controller(self.ui.put)
        self.factory = Mock()
        self.conn = self.factory.return_value
        self.cursor = self.conn.cursor.return_value
        self.cursor.description = [("n",)]
        self.cursor.fetchmany.side_effect = [[(1,)], []]
        self.cursor.messages = []
        self.cursor.nextset.return_value = False
        self.ready = threading.Event()
        self.release = threading.Event()
        self.closed = threading.Event()
        self.conn.close.side_effect = self.closed.set
        self.enterContext(patch("package.worker.main.connect", self.factory))
        self.addCleanup(self.release.set)
        self.addCleanup(self.c.shutdown)

    def start(self, request=None):
        self.c.start(1, request or query_request(), self.events.append)

    def finish(self):
        while self.c.active(1):
            self.ui.get(timeout=3)()
        return self.events[-1]["status"]

    def stall(self, *args):
        self.ready.set()
        self.release.wait(5)

    def test_capacity_limit_does_not_open_another_connection(self):
        with patch("package.core.controller._capacity", threading.BoundedSemaphore(0)):
            self.start()
            self.assertEqual(self.finish(), "error")
            self.factory.assert_not_called()

    def test_one_run(self):
        self.start()
        with self.assertRaises(ValueError):
            self.start()
        self.assertEqual(self.finish(), "ok")
        self.assertEqual([e["type"] for e in self.events], ["columns", "rows", "done"])
        self.assertEqual(self.events[-1]["displayed"], 1)

    def test_window_reuse(self):
        self.start()
        old = self.ui.get(timeout=3)
        self.assertTrue(self.closed.wait(2))
        self.c.close(1)
        self.cursor.fetchmany.side_effect = [[(2,)], []]
        self.start()
        old()
        self.assertEqual(self.events, [])
        self.assertEqual(self.finish(), "ok")
        self.assertEqual(self.events[1]["values"], [["2"]])

    def test_cancel_after_completion_preserves_error(self):
        self.factory.side_effect = RuntimeError("sensitive")
        self.start()
        first, last = self.ui.get(timeout=3), self.ui.get(timeout=3)
        self.c.cancel(1)
        first()
        last()
        self.assertEqual(self.events[-1]["status"], "error")
        self.assertNotIn("sensitive", str(self.events))

    def test_cancel_during_login_prevents_execution(self):
        self.factory.side_effect = lambda *args: self.stall() or self.conn
        self.start()
        self.assertTrue(self.ready.wait(2))
        self.c.cancel(1)
        self.assertEqual(self.finish(), "cancelled")
        self.release.set()
        self.assertTrue(self.closed.wait(2))
        self.conn.cursor.assert_not_called()

    def test_cancel_stalled_query_skips_remaining_batches(self):
        req = query_request()
        req["batches"].append(dict(line=5, sql="SELECT 2"))
        self.cursor.execute.side_effect = self.stall
        self.cursor.cancel.side_effect = self.release.set
        self.start(req)
        self.assertTrue(self.ready.wait(2))
        self.c.cancel(1)
        self.c.cancel(1)
        self.assertEqual(self.finish(), "cancelled")
        self.assertTrue(self.closed.wait(2))
        self.cursor.cancel.assert_called_once()
        self.cursor.execute.assert_called_once()
        self.cursor.close.assert_called_once()
        self.assertEqual(len(self.events), 1)

    def test_timeout_does_not_wait_for_stuck_driver(self):
        req = catalog_request("cat", PROFILE, "tables")
        req["limits"]["wallSeconds"] = 1
        self.cursor.fetchmany.side_effect = self.stall
        interrupted = threading.Event()
        self.cursor.cancel.side_effect = interrupted.set
        self.start(req)
        self.assertTrue(self.ready.wait(2))
        self.assertEqual(self.finish(), "timeout")
        self.assertTrue(interrupted.wait(2))
        self.assertFalse(self.closed.is_set())
        self.release.set()
        self.assertTrue(self.closed.wait(2))
        self.assertTrue(self.ui.empty())

    def test_shutdown_while_queue_full(self):
        self.cursor.fetchmany.side_effect = [[(n,)] for n in range(20)] + [[]]
        callbacks = queue.Queue()

        def dispatch(callback):
            callbacks.put(callback)
            if callbacks.qsize() == 8:
                self.ready.set()

        self.c.dispatch = dispatch
        self.start()
        self.assertTrue(self.ready.wait(2))
        self.c.shutdown()
        self.assertTrue(self.closed.wait(2))
        while not callbacks.empty():
            callbacks.get()()
        self.assertEqual(self.events, [])
