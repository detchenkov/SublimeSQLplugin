import re
import unittest

from package.core import library
from package.core.batches import split_batches


class LibraryTests(unittest.TestCase):
    def test_reports_are_single_read_only_batches_without_statement_text(self):
        for name, sql in library.REPORTS.items():
            with self.subTest(name=name):
                self.assertEqual(library.script(name, "db"), sql)
                self.assertEqual(len(split_batches(sql, 1)), 1)
                code = re.sub(r"--.*", "", sql).strip().lower()
                self.assertTrue(code.startswith("select "))
                self.assertNotRegex(code, r"\b(into|exec|execute|update|delete|insert|alter|drop|dbcc)\b")
                self.assertNotIn("dm_exec_sql_text", code)

    def test_report_coverage_and_scope(self):
        self.assertIn("sys.databases", library.REPORTS["Database health overview"])
        self.assertIn("index_id IN (0, 1)", library.REPORTS["Top tables by space"])
        usage = library.REPORTS["Index usage"]
        self.assertIn("LEFT JOIN sys.dm_db_index_usage_stats", usage)
        self.assertIn("database_id = DB_ID()", usage)
        self.assertIn("reset", usage.lower())
        combined = "\n".join(library.REPORTS.values())
        for source in ("database_files", "dm_exec_requests", "dm_os_wait_stats",
                       "backupset", "sysjobs", "dm_db_index_physical_stats"):
            self.assertIn(source, combined)

    def test_index_candidates_have_context_and_exclude_unique_indexes(self):
        unused = library.REPORTS["Unused indexes"]
        for sql in (unused, library.REPORTS["Index usage"]):
            self.assertIn("sqlserver_start_time", sql)
            self.assertIn("database_id = DB_ID()", sql)
        for condition in ("is_unique = 0", "is_disabled = 0", "is_hypothetical = 0",
                          "user_seeks, 0) = 0", "user_scans, 0) = 0", "user_lookups, 0) = 0"):
            self.assertIn(condition, unused)
        missing = library.REPORTS["Missing indexes"]
        self.assertIn("dm_db_missing_index_group_stats", missing)
        self.assertIn("database_id = DB_ID()", missing)

    def test_cache_rankings_use_different_metrics_and_no_plans(self):
        for label, metric in (("CPU", "total_worker_time"), ("logical reads", "total_logical_reads")):
            sql = library.REPORTS["Top cached queries by " + label]
            self.assertIn("ORDER BY q." + metric + " DESC", sql)
            self.assertIn("query_hash", sql)
            self.assertIn("creation_time", sql)
            self.assertNotIn("dm_exec_query_plan", sql)

    def test_activity_scope_and_agent_session(self):
        server = library.REPORTS["Server uptime and memory"]
        self.assertIn("sqlserver_start_time", server)
        self.assertIn("physical_memory_in_use_kb", server)
        transactions = library.REPORTS["Open transactions"]
        self.assertIn("dm_tran_database_transactions", transactions)
        self.assertIn("database_id = DB_ID()", transactions)
        running = library.REPORTS["Running SQL Server Agent jobs"]
        self.assertIn("MAX(session_id)", running)
        self.assertIn("start_execution_date IS NOT NULL", running)
        self.assertIn("stop_execution_date IS NULL", running)

    def test_drafts_inert_even_for_tricky_database_names(self):
        for name in library.TASKS:
            with self.subTest(name=name):
                draft = library.script(name, "Shop]; DROP TABLE t;--")
                self.assertIn("[Shop]]; DROP TABLE t;--]", draft)
                self.assertIn("review", draft.lower())
                self.assertTrue(all(line.startswith("--") for line in draft.splitlines()))
        combined = "\n".join(library.TASKS.values())
        for operation in ("BACKUP DATABASE", "RESTORE DATABASE", "DBCC SHRINKFILE",
                          "DBCC CHECKDB", "ALTER INDEX", "UPDATE STATISTICS",
                          "sp_start_job", "KILL", "sp_stop_job", "DBCC SHRINKDATABASE",
                          "WITH DIFFERENTIAL", "BACKUP LOG"):
            self.assertIn(operation, combined)
        self.assertNotIn("WITH REPLACE", combined)

    def test_invalid_draft_inputs(self):
        for db in ("", " ", "db\rGO", "db\nSELECT 1", "db\x00", "a\u2028b"):
            with self.subTest(db=db), self.assertRaises(ValueError):
                library.script(next(iter(library.TASKS)), db)
        with self.assertRaises(KeyError):
            library.script("unknown", "db")
