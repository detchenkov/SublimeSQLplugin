import unittest

from package.core.batches import split_batches
from package.core.library import REPORTS
from package.core.tsql import definition_text, confirmation_reason


class ConfirmationTests(unittest.TestCase):
    def test_runs_immediately(self):
        for sql in (
            "SELECT 1; INSERT t VALUES (1); EXEC dbo.p; CREATE TABLE t(x int)",
            "UPDATE t SET x=1 WHERE id=2; DELETE FROM t WHERE id=3",
            "UPDATE t SET x=(SELECT MAX(x) FROM s WHERE y=2) FROM t WHERE t.id=1",
            "WITH a AS (SELECT * FROM t) DELETE FROM a WHERE id=1",
            "UPDATE STATISTICS dbo.t; IF UPDATE(x) PRINT 1",
            "SELECT 'it''s DROP', [DELETE], \"TRUNCATE\" /* UPDATE /* DELETE */ */ -- DROP",
            "ALTER TABLE t ADD FOREIGN KEY (x) REFERENCES s(x) ON DELETE CASCADE ON UPDATE CASCADE",
            "DELETE t FROM t JOIN s ON s.id=t.id WHERE s.x=1",
            "UPDATE t SET x=CASE WHEN y=1 THEN 2 ELSE 3 END WHERE id=2",
            "EXEC(N'DELETE FROM t')",
            *REPORTS.values(),
        ):
            with self.subTest(sql=sql):
                self.assertIsNone(confirmation_reason(split_batches(sql, 1)))

    def test_confirms_once_for_first_risky_statement(self):
        for sql, reason in (
            ("SELECT 1; DROP TABLE IF EXISTS t; DELETE t", "DROP"),
            ("SELECT 1\nGO\nTrUnCaTe TABLE t", "TRUNCATE"),
            ("ALTER TABLE t DROP COLUMN x", "DROP"),
            ("UPDATE t SET x=(SELECT x FROM s WHERE id=1)", "UPDATE without WHERE"),
            ("UPDATE t SET x=1 -- WHERE id=2\nSELECT 1 WHERE 1=1", "UPDATE without WHERE"),
            ("DELETE FROM t /* WHERE x=1 */; SELECT 1 WHERE 1=1", "DELETE without WHERE"),
            ("DELETE t\nUPDATE s SET x=1 WHERE y=2", "DELETE without WHERE"),
            ("UPDATE t SET x='WHERE'\nGO\nSELECT 1 WHERE 1=1", "UPDATE without WHERE"),
            ("WITH a AS (SELECT * FROM t WHERE id=2) DELETE FROM a", "DELETE without WHERE"),
            ("DELETE FROM t WHERE id=1; DELETE FROM s", "DELETE without WHERE"),
        ):
            with self.subTest(sql=sql):
                self.assertEqual(confirmation_reason(split_batches(sql, 1)), reason)


class DefinitionTests(unittest.TestCase):
    def test_only_header_changes(self):
        for verb in ("CREATE", "aLTeR"):
            for keyword in ("proc", "PROCEDURE"):
                prefix = "-- CREATE PROC x\r\n/* a /* b */ c */ "
                tail = " /* comment */ " + keyword + " dbo.p AS\rSELECT 'CREATE PROC';"
                self.assertEqual(definition_text("procedures", prefix + verb + tail),
                                 "-- CREATE PROC x\n/* a /* b */ c */ CREATE OR ALTER"
                                 + tail.replace("\r", "\n"))

    def test_other_module_headers(self):
        for kind, keyword in (("functions", "Function"), ("triggers", "TRIGGER"), ("views", "view")):
            for verb in ("CREATE", "alter", "CREATE OR ALTER"):
                with self.subTest(kind=kind, verb=verb):
                    tail = " /* header */ " + keyword + " dbo.x AS SELECT 'CREATE VIEW'"
                    self.assertEqual(definition_text(kind, "-- comment\r\n" + verb + tail),
                                     "-- comment\nCREATE OR ALTER" + tail)

    def test_preserve_other_headers(self):
        for sql in ("create or alter proc p", "CREATE VIEW v", "SELECT 'CREATE PROC p'",
                    "CREATE [PROC] x", "CREATE PROCEDUREX p", "/* CREATE PROC */"):
            with self.subTest(sql=sql):
                self.assertEqual(definition_text("procedures", sql), sql)
        self.assertEqual(definition_text("views", "CREATE PROC p\r\n"), "CREATE PROC p\n")
