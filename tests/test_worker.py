import unittest
from unittest.mock import patch

from package.core.request import build_request
from package.worker.cancellation import Cancellation
from package.worker.main import run
from tests.test_profiles import PROFILE


def rejected(request):
    events = []
    with patch("package.worker.main.connect") as connect:
        status, _, _ = run(request, lambda kind, **f: events.append(dict(type=kind, **f)), Cancellation())
        connect.assert_not_called()
    if status != "error":
        raise AssertionError("Expected request rejection")
    return events


def query_request():
    return build_request("run-1", PROFILE, "\n\n\nSELECT 1 AS n;", [(17, 3)])


class WorkerTests(unittest.TestCase):
    def test_refusal(self):
        for change in [dict(op="unknown"), dict(v=2), dict(profile={}), dict(batches=[]),
                       dict(limits=query_request()["limits"] | {"rows": -1})]:
            events = rejected(query_request() | change)
            self.assertEqual([e["type"] for e in events], ["error"])

    def test_worker_revalidates_live_profile(self):
        for change in (dict(environment="prod"), dict(driver="Other"), dict(password="x")):
            events = rejected(query_request() | dict(op="execute", profile=PROFILE | change))
            self.assertEqual([e["type"] for e in events], ["error"])
            self.assertIn("Invalid", events[0]["text"])
