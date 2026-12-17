"""One active request per window. Only dispatched callbacks touch editor state."""
import threading
import time

from ..worker.main import run
from ..worker.cancellation import Cancellation

# A stuck driver may outlive its deadline. Bound outstanding native calls across windows.
_capacity = threading.BoundedSemaphore(8)


class _Job:
    def __init__(self, request, emit):
        self.request = request
        self.emit = emit
        self.started = time.monotonic()
        self.slots = threading.BoundedSemaphore(8)
        self.lock = threading.Lock()
        self.cancel = Cancellation()
        self.displayed = 0
        self.finished = False


class Controller:
    def __init__(self, dispatch):
        self.dispatch = dispatch
        self.jobs = {}

    def active(self, window_id):
        return window_id in self.jobs

    def start(self, window_id, request, emit):
        if self.active(window_id):
            raise ValueError("A query is already running in this window.")
        job = self.jobs[window_id] = _Job(request, emit)
        job.timer = threading.Timer(request["limits"]["wallSeconds"], self._finish,
                                    (window_id, job, "timeout"))
        job.timer.daemon = True
        job.timer.start()
        threading.Thread(target=self._run, args=(window_id, job), daemon=True).start()
        return request["id"]

    def cancel(self, window_id):
        if job := self.jobs.get(window_id):
            self._finish(window_id, job, "cancelled")

    def close(self, window_id):
        if job := self.jobs.pop(window_id, None):
            self._finish(window_id, job, "closed")

    def shutdown(self):
        for window_id in list(self.jobs):
            self.close(window_id)

    def _finish(self, key, job, status, truncated=False):
        # The timer, user and database thread race for a single terminal event.
        with job.lock:
            if job.finished:
                return
            job.finished = True
            job.timer.cancel()
            if status in ("cancelled", "timeout", "closed"):
                job.cancel.stop()
        if status == "closed":
            return
        elapsed = int((time.monotonic() - job.started) * 1000)

        def deliver():
            if self.jobs.get(key) is job:
                del self.jobs[key]
                job.emit(dict(v=1, id=job.request["id"], type="done", status=status,
                              displayed=job.displayed, truncated=truncated, elapsedMs=elapsed))

        # No queue slot required, even when the editor has fallen behind.
        self.dispatch(deliver)

    def _post(self, key, job, kind, **fields):
        while not job.slots.acquire(timeout=0.05):
            job.cancel.check()

        def deliver():
            job.slots.release()
            if self.jobs.get(key) is not job or job.cancel.stopped.is_set():
                return
            if kind == "rows":
                job.displayed += len(fields["values"])
            job.emit(dict(v=1, id=job.request["id"], type=kind, **fields))

        job.cancel.check()
        self.dispatch(deliver)

    def _run(self, key, job):
        def emit(kind, **fields):
            self._post(key, job, kind, **fields)

        acquired = _capacity.acquire(blocking=False)
        try:
            job.cancel.check()
            if acquired:
                status, _, truncated = run(job.request, emit, job.cancel)
            else:
                emit("error", batch=1, sqlstate="", text="Too many outstanding database requests.")
                status, truncated = "error", False
        except Exception:
            # Raw exceptions may contain SQL or credentials.
            status, truncated = "failed", False
        finally:
            if acquired:
                _capacity.release()
        self._finish(key, job, status, truncated)
