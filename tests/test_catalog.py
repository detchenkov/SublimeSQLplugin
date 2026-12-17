import unittest
from itertools import islice
from unittest.mock import Mock

from package.core.catalog import KINDS, PAGE_SIZE, catalog_request
from package.core.protocol import decode, encode
from package.core.request import LIMITS
from package.worker.catalog import catalog
from package.worker.credentials import CredentialUnavailable
from tests.test_profiles import PROFILE
from tests.test_worker import rejected


def rejected_request(**fields):
    request = dict(v=1, id="catalog", op="catalog", profile=PROFILE, kind="procedures",
                   offset=0, limits=LIMITS.copy()) | fields
    return rejected(request)


def catalog_page(**fields):
    request = catalog_request("catalog", PROFILE, "procedures") | fields
    cursor = Mock()
    records = iter((i, "dbo", f"p_{i}") for i in range(request["offset"], 5))
    cursor.fetchmany.side_effect = lambda size: list(islice(records, size))
    conn = Mock()
    conn.cursor.return_value = cursor
    events = []
    status, displayed, truncated = catalog(
        request, lambda profile, limits: conn,
        lambda kind, **data: events.append(dict(type=kind, **data)))
    events.append(dict(type="done", status=status, displayed=displayed, truncated=truncated))
    return events


def rows(events):
    return [row for event in events for row in event.get("values", [])]


class CatalogTests(unittest.TestCase):
    def test_catalog_categories(self):
        for kind in (*KINDS, "databases"):
            with self.subTest(kind=kind):
                cursor = Mock()
                record = ("db",) if kind == "databases" else (1, "dbo", "obj")
                cursor.fetchmany.side_effect = [[record], []]
                events, result = self.live_adapter(cursor, kind=kind)
                self.assertEqual(result, ("ok", 1, False))
                self.assertEqual(rows(events), [list(map(str, record))])

    def test_offset_and_last_page(self):
        all_rows = rows(catalog_page())
        self.assertGreater(len(all_rows), 3)
        first = catalog_page(limits=LIMITS | dict(rows=2))
        self.assertEqual(rows(first), all_rows[:2])
        self.assertTrue(first[-1]["truncated"])
        last = catalog_page(offset=len(all_rows)-2, limits=LIMITS | dict(rows=2))
        self.assertEqual(rows(last), all_rows[-2:])
        self.assertFalse(last[-1]["truncated"])

    def test_selected_page_size_and_offset(self):
        all_rows = rows(catalog_page())
        page = catalog_page(**catalog_request("catalog", PROFILE, "procedures", offset=2, page_size=1))
        self.assertEqual(rows(page), all_rows[2:3])
        self.assertTrue(page[-1]["truncated"])

    def test_invalid_page_size_is_rejected_at_both_boundaries(self):
        for size in (0, -1, 5001, True, 1.5, "2", None):
            with self.subTest(size=size):
                self.assertEqual(rejected_request(page_size=size)[-1]["type"], "error")
                with self.assertRaises(ValueError):
                    catalog_request("catalog", PROFILE, "tables", page_size=size)

    def test_byte_limit_shortens_page_without_skipping_rows(self):
        all_rows = rows(catalog_page())
        limits = LIMITS | dict(bytes=sum(len(cell.encode()) for cell in all_rows[0]))
        page = catalog_page(limits=limits)
        self.assertEqual(rows(page), all_rows[:1])
        self.assertTrue(page[-1]["truncated"])
        self.assertEqual(rows(catalog_page(offset=page[-1]["displayed"])), all_rows[1:])
        self.assertEqual(catalog_page(limits=LIMITS | dict(bytes=1))[-1]["status"], "error")

    def test_worker_rejects_malformed_metadata_requests(self):
        for change in (dict(kind="sql"), dict(kind=[]), dict(offset=True), dict(offset=-1),
                       dict(object_id="1; SELECT 1"), dict(object_id=False), dict(object_id=2**31),
                       dict(batches=[dict(sql="SELECT 1", line=1)]), dict(profile={}),
                       dict(kind="databases", object_id=1), dict(limits=LIMITS | dict(rows=1001))):
            with self.subTest(change=change):
                events = rejected_request(**change)
                self.assertEqual([e["type"] for e in events], ["error"])

    def live_adapter(self, cursor, kind="procedures", **fields):
        request = catalog_request("catalog", PROFILE, kind, **fields)
        conn = Mock()
        conn.cursor.return_value = cursor
        events = []

        def emit(kind, **event):
            events.append(decode(encode(dict(v=1, id="catalog", type=kind, **event)), "catalog"))

        result = catalog(request, lambda profile, limits: conn, emit)
        cursor.close.assert_called_once()
        conn.close.assert_called_once()
        self.assertEqual(conn.timeout, 30)
        return events, result

    def test_definition_preserves_every_character_and_binds_id(self):
        cursor = Mock()
        source = "  SELECT N'🌍'\r\n" * 2000
        cursor.fetchone.return_value = (source,)
        events, result = self.live_adapter(cursor, object_id="123456")
        self.assertEqual(result[0], "ok")
        self.assertGreater(len(rows(events)), 1)
        self.assertEqual("".join(row[0] for row in rows(events)), source)
        sql, *params = cursor.execute.call_args.args
        self.assertNotIn("123456", sql)
        self.assertIn(123456, params)

    def test_no_partial_or_hidden_definition(self):
        for record in (None, (None,), ("x" * (LIMITS["bytes"] + 1),)):
            cursor = Mock()
            cursor.fetchone.return_value = record
            events, result = self.live_adapter(cursor, object_id=37)
            self.assertEqual(result[0], "error")
            self.assertEqual([e["type"] for e in events], ["error"])

    def test_large_catalog_page_is_independent_of_query_row_limit(self):
        cursor = Mock()
        data = ((i, "dbo", "p") for i in range(5001))
        cursor.fetchmany.side_effect = lambda size: list(islice(data, size))
        events, result = self.live_adapter(cursor, page_size=5000)
        self.assertEqual(result, ("ok", 5000, True))
        self.assertEqual(rows(events)[-1], ["4999", "dbo", "p"])
        self.assertEqual(cursor.execute.call_args.args[-1], 5001)
        self.assertEqual(LIMITS["rows"], 1000)

    def test_bound_page_and_lookahead(self):
        cursor = Mock()
        data = [(i, "dbo", "p_" + str(i)) for i in range(1, PAGE_SIZE + 2)]

        def fetch(size):
            self.assertLessEqual(size, 50)
            result = data[:size]
            del data[:size]
            return result

        cursor.fetchmany.side_effect = fetch
        events, result = self.live_adapter(cursor, offset=12345)
        self.assertEqual(result, ("ok", 1000, True))
        self.assertEqual(rows(events)[0], ["1", "dbo", "p_1"])
        self.assertEqual(len(rows(events)), PAGE_SIZE)
        sql, *params = cursor.execute.call_args.args
        self.assertNotIn("12345", sql)
        self.assertIn(12345, params)
        self.assertIn(PAGE_SIZE + 1, params)

    def test_sanitized_driver_failure(self):
        cursor = Mock()
        cursor.execute.side_effect = RuntimeError("private diagnostic")
        events, result = self.live_adapter(cursor)
        self.assertEqual(result[0], "error")
        self.assertNotIn("private diagnostic", str(events))

    def test_catalog_login_reports_known_cause_without_raw_details(self):
        errors = []
        catalog(catalog_request("catalog", PROFILE, "views"),
                Mock(side_effect=Exception("28000", "TEST_SECRET (18456); (4060)")),
                lambda kind, **fields: errors.append(fields))
        self.assertIn("4060", errors[0]["text"])
        self.assertNotIn("TEST_SECRET", str(errors))

    def test_missing_sql_login_identifies_only_credential_target(self):
        req = catalog_request("catalog", PROFILE | dict(authentication="sql"), "views")
        errors = []
        result = catalog(req, Mock(side_effect=CredentialUnavailable("private diagnostic")),
                         lambda kind, **fields: errors.append(fields["text"]))
        self.assertEqual(result[0], "error")
        self.assertIn("SublimeSqlServer/sample/example.invalid", errors[0])
        self.assertIn("Windows Credential Manager", errors[0])
        self.assertNotIn("private diagnostic", errors[0])
