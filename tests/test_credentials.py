import ctypes
import unittest
from unittest.mock import Mock, patch

from package.core.catalog import catalog_request
from package.core.profiles import DRIVERS, validate_profile
from package.core.request import LIMITS, build_request, preview
from package.worker.diagnostics import InteractiveBusy
from package.worker.main import valid
from package.worker.odbc_runner import connect, execute
from tests.test_profiles import PROFILE


SQL_PROFILE = PROFILE | dict(authentication="sql")


class SqlLogin(unittest.TestCase):
    def setUp(self):
        self.driver = Mock()
        self.driver.drivers.return_value = [PROFILE["driver"]]
        driver_patch = patch("package.vendor.pyodbc", self.driver, create=True)
        driver_patch.start()
        self.addCleanup(driver_patch.stop)
        windows = patch("ctypes.WinDLL", create=True)
        self.api = windows.start().return_value
        self.addCleanup(windows.stop)
        self.api.CredReadW.return_value = False

    def supply(self, blob):
        data = ctypes.create_string_buffer(blob)

        def read(target, kind, flags, output):
            self.assertEqual((target, kind, flags), ("SublimeSqlServer/sample/example.invalid", 1, 0))
            record = output._obj._type_()
            record.UserName = "user};name"
            record.CredentialBlobSize = len(blob)
            record.CredentialBlob = ctypes.addressof(data)
            self.record = record
            ctypes.cast(output, ctypes.POINTER(type(output._obj)))[0] = ctypes.pointer(record)
            return True

        self.api.CredReadW.side_effect = read

    def test_sql_credentials_are_quoted_and_released(self):
        self.supply("fäkë};Encrypt=no".encode("utf-16-le"))
        connect(SQL_PROFILE, LIMITS)
        args, kwargs = self.driver.connect.call_args
        self.assertIn("UID={user}};name};PWD={fäkë}};Encrypt=no};", args[0])
        self.assertNotIn("Trusted_Connection", args[0])
        self.assertIn("Encrypt=yes;TrustServerCertificate=no;", args[0])
        self.assertEqual(kwargs, dict(autocommit=True, timeout=5))
        self.api.CredFree.assert_called_once()

    def test_interactive_requests(self):
        profile = PROFILE | dict(authentication="azure_mfa", driver=DRIVERS[-1])
        self.driver.drivers.return_value = list(DRIVERS)
        query = build_request("q", profile, "select 1", [(0, 0)])
        self.assertIn("Microsoft Entra ID (MFA)", preview(query, "buffer"))
        for request in (query, catalog_request("c", profile, "tables")):
            self.assertTrue(valid(request))
            self.assertFalse(valid(request | dict(profile=PROFILE)))
            self.assertEqual(request["limits"]["wallSeconds"], 210)
            connect(profile, request["limits"])
            args, kwargs = self.driver.connect.call_args
            self.assertIn("Authentication=ActiveDirectoryInteractive;Encrypt=yes;TrustServerCertificate=no;", args[0])
            self.assertEqual(kwargs["timeout"], 120)
            for key in ("UID=", "PWD=", "Trusted_Connection="):
                self.assertNotIn(key, args[0])
        connect(profile | dict(username="name};test", driver=DRIVERS[0]), query["limits"])
        self.assertIn("UID={name}};test};", self.driver.connect.call_args.args[0])
        self.api.CredReadW.assert_not_called()
        for bad in (profile | dict(password="secret"), profile | dict(trust_server_certificate=True),
                    PROFILE | dict(username="test"), profile | dict(driver=DRIVERS[0])):
            with self.assertRaises(ValueError):
                validate_profile(bad)

    def test_interactive_cancel_releases_dialog_lock(self):
        profile = PROFILE | dict(authentication="azure_mfa", username="test@example.invalid")
        request = build_request("q", profile, "select 1", [(0, 0)])

        def sign_in(*args, **kwargs):
            with self.assertRaises(InteractiveBusy):
                connect(profile, request["limits"])
            raise Exception("HY008", "private driver text")

        self.driver.connect.side_effect = sign_in
        events = []
        execute(request, connect, lambda kind, **kw: events.append(kw))
        self.assertEqual(events[0]["text"], "Microsoft sign-in cancelled.")
        self.driver.connect.side_effect = None
        connect(profile, request["limits"])

    def test_windows_skips_credentials(self):
        connect(PROFILE, LIMITS)
        self.api.CredReadW.assert_not_called()

    def test_sql_certificate_exception_does_not_change_other_connections(self):
        self.supply("FAKE_SECRET".encode("utf-16-le"))
        for options, expected in (({"trust_server_certificate": True}, "yes"),
                                  ({"trust_server_certificate": False}, "no"), ({}, "no")):
            connect(SQL_PROFILE | options, LIMITS)
            self.assertIn(f"Encrypt=yes;TrustServerCertificate={expected};",
                          self.driver.connect.call_args.args[0])

    def run_sql(self):
        request = build_request("a", SQL_PROFILE, "select 1", [(0, 0)])
        events = []
        result = execute(request, connect, lambda kind, **kw: events.append(kw))
        self.assertEqual(result, ("error", 0, False))
        return events[0]["text"]

    def test_missing_credential_stops_before_connect(self):
        text = self.run_sql()
        self.assertIn("Windows Credential Manager", text)
        self.assertIn("SublimeSqlServer/sample/example.invalid", text)
        self.driver.connect.assert_not_called()
        self.api.CredFree.assert_not_called()

    def test_malformed_credential_is_released_and_withheld(self):
        self.supply(b"FAKE_SECRET")
        text = self.run_sql()
        self.assertIn("Windows Credential Manager", text)
        self.assertNotIn("FAKE_SECRET", text)
        self.api.CredFree.assert_called_once()
        self.driver.connect.assert_not_called()

    def test_driver_login_diagnostics_are_withheld(self):
        self.supply("FAKE_SECRET".encode("utf-16-le"))
        self.driver.connect.side_effect = Exception("28000", "user};name FAKE_SECRET")
        text = self.run_sql()
        self.assertNotIn("FAKE_SECRET", text)
        self.assertNotIn("user", text)
