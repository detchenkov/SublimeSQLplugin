# Test SQL Server Explorer

Use synthetic data. Keep credentials, connection strings, screenshots with identifying details and real query output outside the repository.

## Run the offline suite

From the repository root on Windows x64 with Python 3.14, open a fresh PowerShell session with no live test variables set.

```powershell
python -B -m unittest discover -s tests -v
```

Expect the live tests to be skipped. For editor checks, install the package using the [README](../README.md). Confirm that a clean installation has no profiles and that **Select Connection** offers **Manage Connections**. Enable the [optional shortcuts](../GUIDE.md#keyboard-and-object-explorer) before testing function keys.

## Offline checks with test fixtures

| Fixture | Expected |
|---|---|
| One caret on a nonblank buffer | Run the whole buffer. Prompt once for DROP, TRUNCATE or an UPDATE or DELETE missing its own WHERE. Otherwise run immediately, including in DBA tabs. |
| Long text beside short values | F6 and Enter show wrapped values. Esc returns to the aligned grid. |
| Open a procedure, function, trigger and view with CRLF | T-SQL syntax, CREATE OR ALTER, no visible carriage returns. |
| Expand an object type and load more | No prompt. Default page size 1,000. Custom page sizes advance by the number returned. |
| One reversed selection covering lines 4–6 | Only the marked text reaches the database thread. The first line is 4. |
| Whitespace selection over a nonempty script, multiple cursors, or blank file | Clear error and no execution. |
| Change buffer, close window or switch profiles during preview | Discard the pending job. |
| Working directory with spaces and Unicode | Same output as a simple ASCII path. |
| 1,001 rows spread over two result sets | At most 1,000 shown in total. Indicate the omitted rows. |
| Repeated wide emoji strings and binary data | No broken Unicode, raw binary dump or oversized event. Show truncation. |
| A worker that never responds | Cancel remains usable. The deadline releases the UI and suppresses late results even if the driver remains stuck. |
| A secret-shaped test value in an exception | Value absent from panel diagnostics and logs. |

### Parser fixture

Use this text starting at buffer line 1 with LF and CRLF. Expect two nonempty batches beginning on lines 1 and 9. Repeat starting at line 4 and expect 4 and 12. Do not trim source newlines before recording positions.

```sql
SELECT N'one
GO
two' AS [label];
/* outer /* nested */
GO
*/
SELECT 2 AS [GO];
go -- boundary
SELECT 'it''s GO' AS [a]]b];
GO
```

Also test a double-quoted identifier spanning a GO line and a separator inside a line comment. Reject a final GO 2, GO 0, :r, :setvar or !! command before executing earlier valid batches. Reject an unterminated quoted string or comment. Treat the two characters GO in a string as data.

## Run the integration tests

Only the integration suite restricts labels to `dev`, `development`, `test`, `qa`, `staging` or `local`. The four integration tests require **both** environment variables below. They use the selected authentication method, a local temporary table, a deliberate SQL error and a delay. Use a separate PowerShell session with an approved test profile JSON file containing the [example profile fields](../GUIDE.md#configure-a-profile-manually) and any approved certificate setting, outside the project.

```powershell
$env:SUBLIME_SQL_PROFILE_FILE = 'C:\private\test-profile.json'
$env:SUBLIME_SQL_LIVE = 'TEST_ONLY'
try {
    python -m unittest tests.test_live -v
} finally {
    Remove-Item Env:SUBLIME_SQL_LIVE, Env:SUBLIME_SQL_PROFILE_FILE
}
```

## Check live queries manually

Use a designated test database with permission to read and create local temporary tables. Leave production credentials out of the setup. Use a fresh run for each block. No permanent schema changes are required.

**Target and result sets** — Match DB_NAME() against the chosen database. Confirm two columns with the same label survive. Check empty text, NULL and Unicode separately.

```sql
SELECT DB_NAME() AS current_database;
SELECT N'café' AS label, N'' AS label, NULL AS missing, N'NULL' AS literal;
```

**Connection lifetime** — Run the complete block and expect 42. A separate run of the last SELECT should report a missing temporary table.

```sql
CREATE TABLE #probe (n int);
INSERT INTO #probe VALUES (42);
GO
SELECT n FROM #probe;
```

**Error handling** — Expect the first result and an error in batch 2. Batch 3 must never execute. Repeat from a selection lower in the file to check line mapping.

```sql
SELECT 1 AS first_result;
GO
THROW 50000, 'Expected test failure', 1;
GO
SELECT 3 AS unexpected;
```

**Cancellation** — Cancel after one second. Verify the editor stays responsive, the cursor receives a cancellation request and the next run succeeds. Repeat with a short query timeout. Do not infer server rollback from client status.

```sql
WAITFOR DELAY '00:00:10';
SELECT 1 AS finished;
```

## Memory and responsiveness

Use the same project, tabs and other plugins across runs. Use private working set in MiB for Sublime and its plugin hosts. Identify processes by parent and start time to avoid counting unrelated Python jobs. Record CPU and memory once per second where possible. Run three trials and compare medians. Keep peak and resting usage separate.

1. Start Sublime without this plugin. Wait 60 seconds and record a 30-second baseline.
2. Repeat with this plugin enabled but unused. Confirm no helper, server connection or recurring query.
3. Run a small query, then a synthetic large result. Sample peak memory through execution and 30 seconds after completion. Check the editor accepts typing during a delay.
4. Repeat the small query 20 times, replacing output each time. Check for accumulating threads, panels or sustained growth. Unload the plugin during a query and check cleanup.
5. Investigate an idle delta over 20 MiB or continuing growth after warm-up. This threshold is a proposed engineering target, not a measured saving.
