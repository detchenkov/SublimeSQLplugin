"""Cooperative cancellation shared by query and catalog workers."""
from contextlib import contextmanager
import threading


class Cancellation:
    def __init__(self):
        self.stopped = threading.Event()
        self._lock = threading.Lock()
        self._cursor = None

    def check(self):
        if self.stopped.is_set():
            raise InterruptedError

    def stop(self):
        self.stopped.set()
        # SQLCancel can block too. Never wait for it on the editor thread.
        threading.Thread(target=self._interrupt, daemon=True).start()

    def _interrupt(self):
        with self._lock:
            if self._cursor is not None:
                try:
                    self._cursor.cancel()
                except Exception:
                    pass  # The statement may already have completed.

    @contextmanager
    def cursor(self, conn):
        self.check()
        cursor = conn.cursor()
        try:
            with self._lock:
                self.check()
                self._cursor = cursor
            yield cursor
        finally:
            # Wait for any SQLCancel call before freeing its statement handle.
            with self._lock:
                self._cursor = None
            cursor.close()
