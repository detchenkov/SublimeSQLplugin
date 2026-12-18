import unittest
from unittest.mock import Mock, patch

from package.core.profiles import choices, label, validate_profile
from package.core.request import LIMITS, build_request, preview
from package.worker.odbc_runner import connect

PROFILE = dict(id="sample", environment="test", server="example.invalid", database="Example",
               authentication="windows", driver="ODBC Driver 17 for SQL Server")


class Profiles(unittest.TestCase):
    def test_profile_changes_preserve_other_entries_and_reject_stale_edits(self):
        from package.core.profiles import change_profiles
        other = dict(PROFILE, id="Another", trust_server_certificate=False)
        saved = [other]
        added = change_profiles(saved, None, dict(PROFILE, id=" sample "))
        self.assertEqual(added, [other, PROFILE])
        self.assertEqual(saved, [other])
        renamed = dict(PROFILE, id="new", authentication="sql")
        updated = change_profiles(added, PROFILE, renamed)
        self.assertEqual(updated, [other, renamed])
        self.assertEqual(change_profiles(updated, renamed, None), saved)
        with self.assertRaises(ValueError):
            change_profiles(updated, PROFILE, None)

    def test_profile_manager_rejects_duplicate_names_secrets_and_incomplete_profiles(self):
        from package.core.profiles import change_profiles
        for value in (dict(PROFILE, id="SAMPLE"), dict(PROFILE, password="x"), {"id": "missing"}):
            with self.assertRaises(ValueError):
                change_profiles([PROFILE], None, value)
        with self.assertRaises(ValueError):
            change_profiles([PROFILE], {"id": "missing"}, None)

    def test_certificate_exception_is_explicit_and_visible(self):
        for value in (1, 0, "yes", "false", None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_profile(PROFILE | dict(trust_server_certificate=value))
        for enabled in (False, True):
            profile = PROFILE | dict(trust_server_certificate=enabled)
            req = build_request("test", profile, "SELECT 1", [(0, 0)])
            for text in (label(profile), preview(req, "buffer")):
                self.assertEqual("certificate not verified" in text, enabled)

    def test_environment_is_a_label(self):
        for value in (" Production ", "prod", "EU West"):
            profile = validate_profile(PROFILE | dict(environment=value))
            self.assertEqual(profile["environment"], value.strip().lower())
            request = build_request("a", profile, "select 1", [(0, 0)])
            self.assertIn(value.strip().upper(), preview(request, "buffer"))

    def test_explicit_opt_in(self):
        config = dict(profiles=[PROFILE])
        self.assertEqual(choices(config), [])
        self.assertEqual(choices(config | dict(enable_live="true")), [])
        self.assertEqual(choices(config | dict(enable_live=True)), [PROFILE])
        with self.assertRaises(ValueError):
            choices(dict(enable_live=True, profiles=[PROFILE, PROFILE]))

    def test_invalid(self):
        for change in (dict(environment=" "), dict(environment="bad\nlabel"),
                       dict(authentication="other"), dict(password="x"), dict(driver="SQL Server"),
                       dict(database=""), dict(server="x\nb"), dict(id="bad/name"), dict(database=2)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_profile(PROFILE | change)

    def test_preview(self):
        request = build_request("a", PROFILE, "select 1", [(0, 0)])
        self.assertEqual(request["op"], "execute")
        for part in ("TEST", "example.invalid", "Example", "autocommit", "whole buffer"):
            self.assertIn(part, preview(request, "buffer"))
        self.assertIn("Windows sign-in", preview(request, "buffer"))

    def test_sql_profile_and_preview(self):
        profile = PROFILE | dict(authentication="sql")
        request = build_request("a", profile, "select 1", [(0, 0)])
        self.assertEqual(request["profile"], profile)
        self.assertIn("SQL Server sign-in", preview(request, "buffer"))
        self.assertNotIn("Windows sign-in", preview(request, "buffer"))
        for field in ("username", "password", "credential"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_profile(profile | {field: "secret"})

    def test_connection(self):
        driver = Mock()
        driver.drivers.return_value = [PROFILE["driver"]]
        with patch("package.vendor.pyodbc", driver, create=True):
            connect(PROFILE | dict(database="a};Encrypt=no;{b"), LIMITS)
            args, kwargs = driver.connect.call_args
            self.assertIn("DATABASE={a}};Encrypt=no;{b};", args[0])
            self.assertIn("Trusted_Connection=yes;Encrypt=yes;TrustServerCertificate=no;", args[0])
            self.assertEqual(kwargs["timeout"], 5)
            self.assertTrue(kwargs["autocommit"])
            driver.drivers.return_value = []
            with self.assertRaises(ValueError):
                connect(PROFILE, LIMITS)
            driver.connect.assert_called_once()
