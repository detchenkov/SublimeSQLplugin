import unittest

from package.core.batches import split_batches
from package.core.library import REPORTS
from package.core.tsql import definition_text, is_read_only


class ReadTests(unittest.TestCase):
    def test_selects(self):
        for sql in (
            "select 1; SELECT 2\nGO\nSELECT 3 SELECT 4",
            "/* x /* DELETE */ UPDATE */ SELECT N'a''; DROP', [x]]; exec], \"into\" -- INSERT",
            ";WITH [A](x) AS (SELECT (1)), b AS (SELECT * FROM [A]) SELECT x FROM b;",
            "SELECT * FROM t WITH (NOLOCK) WHERE EXISTS (SELECT 1 FROM s)",
            "SELECT name FROM sys.databases ORDER BY name OFFSET ? ROWS FETCH NEXT ? ROWS ONLY",
            "SELECT CASE WHEN DATALENGTH(m.definition) <= ? THEN m.definition END FROM sys.sql_modules m",
        ):
            with self.subTest(sql=sql):
                self.assertTrue(is_read_only(split_batches(sql, 1)))

    def test_reports(self):
        for name, sql in REPORTS.items():
            with self.subTest(name=name):
                self.assertTrue(is_read_only(split_batches(sql, 1)))

    def test_mixed_and_side_effecting_sql(self):
        for sql in (
            "SELECT 1\nGO\nDELETE t", "SELECT 1; dbo.p", "SELECT 1; EXEC(@sql)",
            "SELECT 1 -- x\rUPDATE t SET x=1", "SELECT 1/**/INSERT t VALUES(2)",
            "SELECT * INTO #tmp FROM t", "SELECT NEXT /* x */ VALUE FOR dbo.s",
            "WITH a AS (SELECT * FROM t) DELETE FROM a", "SELECT * FROM OPENQUERY(s, 'exec p')",
            "SELECT 1 BEGIN TRAN", "SELECT 1 DBCC CHECKDB", "SELECT 1 KILL 5",
            "SELECT 1 SET NOCOUNT ON", "SELECT 1 FETCH NEXT FROM cur",
            "SELECT 1 END CONVERSATION @handle", "SELECT 1 {CALL dbo.p}",
            "SELECT 1; SELECT NEXT VALUE FOR dbo.s", "SELECT 1 DISK INIT",
            "EXEC p", "sp_help", "USE d", "SELECT 1; UNKNOWN", "SELECT 1 DROP TABLE t",
        ):
            with self.subTest(sql=sql):
                self.assertFalse(is_read_only([dict(sql=sql)]))
        self.assertFalse(is_read_only(split_batches("SELECT 1\nGO\nUPDATE t SET x=1", 1)))

    def test_uncertain(self):
        self.assertFalse(is_read_only([]))
        for sql in ("", "-- only", "SELECT", "SELECT '", "SELECT [a", "SELECT 1 /*",
                    "SELECT (1", "SELECT 1)", "WITH a AS (SELECT 1)", "WITH x SELECT 1",
                    "WITH a AS (SELECT) SELECT 1", "SELECT FROM t"):
            with self.subTest(sql=sql):
                self.assertFalse(is_read_only([dict(sql=sql)]))


class DefinitionTests(unittest.TestCase):
    def test_only_header_changes(self):
        for verb in ("CREATE", "aLTeR"):
            for keyword in ("proc", "PROCEDURE"):
                prefix = "-- CREATE PROC x\r\n/* a /* b */ c */ "
                tail = " /* comment */ " + keyword + " dbo.p AS\rSELECT 'CREATE PROC';"
                self.assertEqual(definition_text("procedures", prefix + verb + tail),
                                 "-- CREATE PROC x\n/* a /* b */ c */ CREATE OR ALTER"
                                 + tail.replace("\r", "\n"))

    def test_preserve_other_headers(self):
        for sql in ("create or alter proc p", "CREATE VIEW v", "SELECT 'CREATE PROC p'",
                    "CREATE [PROC] x", "CREATE PROCEDUREX p", "/* CREATE PROC */"):
            with self.subTest(sql=sql):
                self.assertEqual(definition_text("procedures", sql), sql)
        self.assertEqual(definition_text("views", "CREATE PROC p\r\n"), "CREATE PROC p\n")
