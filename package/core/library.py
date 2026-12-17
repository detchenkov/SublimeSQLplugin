"""Read-only SQL Server reports and inert maintenance drafts."""

_CACHE_QUERY = """-- Server-wide statement totals for completed executions since compilation. Eviction resets history.
SELECT TOP (50) CONVERT(varchar(18), q.query_hash, 1) AS [Query hash],
       q.creation_time AS [Compiled], q.last_execution_time AS [Last execution],
       q.execution_count AS [Executions],
       CAST(q.total_worker_time / 1000.0 AS decimal(19,2)) AS [CPU ms],
       q.total_logical_reads AS [Logical reads]
FROM sys.dm_exec_query_stats AS q
ORDER BY q.{metric} DESC;"""

REPORTS = {
    "Database health overview": """-- Current database configuration and log reuse status. This does not check integrity.
SELECT name AS [Database], state_desc AS [State], recovery_model_desc AS [Recovery],
       user_access_desc AS [Access], is_read_only AS [Read only],
       compatibility_level AS [Compatibility], page_verify_option_desc AS [Page verify],
       log_reuse_wait_desc AS [Log reuse wait]
FROM sys.databases WHERE database_id = DB_ID();""",

    "Top tables by space": """-- Approximate rows count the heap or clustered index once. Space includes all indexes.
SELECT TOP (100) SCHEMA_NAME(t.schema_id) AS [Schema], t.name AS [Table],
       SUM(CASE WHEN p.index_id IN (0, 1) THEN p.row_count ELSE 0 END) AS [Rows],
       CAST(SUM(p.reserved_page_count) / 128.0 AS decimal(19,2)) AS [Reserved MB],
       CAST(SUM(p.used_page_count) / 128.0 AS decimal(19,2)) AS [Used MB]
FROM sys.tables AS t
JOIN sys.dm_db_partition_stats AS p ON p.object_id = t.object_id
WHERE t.is_ms_shipped = 0
GROUP BY t.schema_id, t.name
ORDER BY [Reserved MB] DESC, [Schema], [Table];""",

    "Index usage": """-- Counters reset on restart or database detach/shutdown. Zero reads alone cannot justify removal.
SELECT TOP (500) SCHEMA_NAME(t.schema_id) AS [Schema], t.name AS [Table], i.name AS [Index],
       COALESCE(u.user_seeks, 0) AS [Seeks], COALESCE(u.user_scans, 0) AS [Scans],
       COALESCE(u.user_lookups, 0) AS [Lookups], COALESCE(u.user_updates, 0) AS [Updates],
       i.is_unique AS [Unique], i.is_disabled AS [Disabled],
       s.sqlserver_start_time AS [Server started]
FROM sys.tables AS t
CROSS JOIN sys.dm_os_sys_info AS s
JOIN sys.indexes AS i ON i.object_id = t.object_id
LEFT JOIN sys.dm_db_index_usage_stats AS u ON u.database_id = DB_ID()
    AND u.object_id = i.object_id AND u.index_id = i.index_id
WHERE t.is_ms_shipped = 0 AND i.type IN (1, 2) AND i.is_hypothetical = 0
ORDER BY [Updates] DESC, [Schema], [Table], [Index];""",

    "Unused indexes": """-- No recorded user reads. Startup bounds the window, but counters may reset later.
-- Review seasonal workloads and dependencies before considering any change.
SELECT TOP (100) SCHEMA_NAME(t.schema_id) AS [Schema], t.name AS [Table], i.name AS [Index],
       COALESCE(u.user_updates, 0) AS [Updates], u.last_user_update AS [Last write],
       s.sqlserver_start_time AS [Server started]
FROM sys.tables AS t
JOIN sys.indexes AS i ON i.object_id = t.object_id
CROSS JOIN sys.dm_os_sys_info AS s
LEFT JOIN sys.dm_db_index_usage_stats AS u ON u.database_id = DB_ID()
    AND u.object_id = i.object_id AND u.index_id = i.index_id
WHERE t.is_ms_shipped = 0 AND i.type = 2 AND i.is_unique = 0
    AND i.is_disabled = 0 AND i.is_hypothetical = 0
    AND COALESCE(u.user_seeks, 0) = 0 AND COALESCE(u.user_scans, 0) = 0
    AND COALESCE(u.user_lookups, 0) = 0
ORDER BY [Updates] DESC, [Schema], [Table], [Index];""",

    "Missing indexes": """-- Optimizer estimates reset on restart. Check overlapping indexes and write costs.
SELECT TOP (100) OBJECT_SCHEMA_NAME(d.object_id) AS [Schema], OBJECT_NAME(d.object_id) AS [Table],
       d.equality_columns AS [Equality], d.inequality_columns AS [Inequality],
       d.included_columns AS [Include], s.user_seeks AS [Seeks], s.user_scans AS [Scans],
       CAST(s.avg_user_impact AS decimal(6,2)) AS [Estimated impact %]
FROM sys.dm_db_missing_index_details AS d
JOIN sys.dm_db_missing_index_groups AS g ON g.index_handle = d.index_handle
JOIN sys.dm_db_missing_index_group_stats AS s ON s.group_handle = g.index_group_handle
WHERE d.database_id = DB_ID()
ORDER BY s.avg_total_user_cost * s.avg_user_impact * (s.user_seeks + s.user_scans) DESC;""",

    "Database files": """-- Logical sizes. Per-file space used is shown for data files only.
SELECT name AS [File], type_desc AS [Type], state_desc AS [State],
       CAST(size / 128.0 AS decimal(19,2)) AS [Size MB],
       CASE WHEN type = 0 THEN CAST(FILEPROPERTY(name, 'SpaceUsed') / 128.0
           AS decimal(19,2)) END AS [Used MB],
       CASE WHEN is_percent_growth = 1 THEN CONCAT(growth, '%')
            ELSE CONCAT(CAST(growth / 128.0 AS decimal(19,2)), ' MB') END AS [Growth]
FROM sys.database_files ORDER BY file_id;""",

    "Transaction log space": """-- Current database across all log files.
SELECT DB_NAME() AS [Database],
       CAST(total_log_size_in_bytes / 1048576.0 AS decimal(19,2)) AS [Size MB],
       CAST(used_log_space_in_bytes / 1048576.0 AS decimal(19,2)) AS [Used MB],
       CAST(used_log_space_in_percent AS decimal(6,2)) AS [Used %]
FROM sys.dm_db_log_space_usage;""",

    "Index fragmentation": """-- LIMITED still scans metadata and can block redo on replicas. Schedule on large databases.
SELECT TOP (100) SCHEMA_NAME(t.schema_id) AS [Schema], t.name AS [Table], i.name AS [Index],
       p.partition_number AS [Partition], p.page_count AS [Pages],
       CAST(p.avg_fragmentation_in_percent AS decimal(6,2)) AS [Fragmentation %]
FROM sys.dm_db_index_physical_stats(DB_ID(), NULL, NULL, NULL, 'LIMITED') AS p
JOIN sys.tables AS t ON t.object_id = p.object_id
JOIN sys.indexes AS i ON i.object_id = p.object_id AND i.index_id = p.index_id
WHERE i.type IN (1, 2) AND p.index_level = 0 AND p.alloc_unit_type_desc = 'IN_ROW_DATA'
    AND t.is_ms_shipped = 0 AND p.page_count >= 1000
ORDER BY [Fragmentation %] DESC, [Pages] DESC;""",

    "Active requests and blocking": """-- Current database snapshot. Negative blocker IDs are special engine values.
SELECT r.session_id AS [Session], r.status AS [Status], r.command AS [Command],
       NULLIF(r.blocking_session_id, 0) AS [Blocked by], r.wait_type AS [Wait],
       r.wait_time AS [Wait ms], r.cpu_time AS [CPU ms], r.total_elapsed_time AS [Elapsed ms]
FROM sys.dm_exec_requests AS r
JOIN sys.dm_exec_sessions AS s ON s.session_id = r.session_id
WHERE r.database_id = DB_ID() AND r.session_id <> @@SPID AND s.is_user_process = 1
ORDER BY [Wait ms] DESC, [Elapsed ms] DESC;""",

    "Open transactions": """-- Current database, including sleeping sessions. Shared transactions may span sessions.
SELECT TOP (100) st.session_id AS [Session], a.transaction_id AS [Transaction],
       a.transaction_begin_time AS [Started], DATEDIFF(minute, a.transaction_begin_time, GETDATE()) AS [Minutes],
       CAST(d.database_transaction_log_bytes_used / 1048576.0 AS decimal(19,2)) AS [Log MB]
FROM sys.dm_tran_database_transactions AS d
JOIN sys.dm_tran_active_transactions AS a ON a.transaction_id = d.transaction_id
JOIN sys.dm_tran_session_transactions AS st ON st.transaction_id = a.transaction_id
WHERE d.database_id = DB_ID() AND st.is_user_transaction = 1 AND st.session_id <> @@SPID
ORDER BY a.transaction_begin_time;""",

    "Server uptime and memory": """-- SQL Server process and host snapshot. Low-memory flags reflect process pressure.
SELECT s.sqlserver_start_time AS [Server started],
       DATEDIFF(minute, s.sqlserver_start_time, GETDATE()) AS [Uptime minutes],
       s.physical_memory_kb / 1024 AS [Host MB], p.physical_memory_in_use_kb / 1024 AS [Process MB],
       p.process_physical_memory_low AS [Physical low], p.process_virtual_memory_low AS [Virtual low]
FROM sys.dm_os_sys_info AS s CROSS JOIN sys.dm_os_process_memory AS p;""",

    "Top cached queries by CPU": _CACHE_QUERY.format(metric="total_worker_time"),
    "Top cached queries by logical reads": _CACHE_QUERY.format(metric="total_logical_reads"),

    "Server wait statistics": """-- Server totals include idle waits and reset on restart or manual clear. Compare snapshots.
SELECT TOP (30) wait_type AS [Wait], waiting_tasks_count AS [Tasks],
       wait_time_ms AS [Total ms], signal_wait_time_ms AS [Signal ms],
       wait_time_ms - signal_wait_time_ms AS [Resource ms]
FROM sys.dm_os_wait_stats WHERE waiting_tasks_count > 0
ORDER BY [Total ms] DESC;""",

    "Backup history": """-- Local msdb history may be pruned or incomplete across replicas. Test restores separately.
SELECT TOP (100) backup_finish_date AS [Finished],
       CASE type WHEN 'D' THEN 'Full' WHEN 'I' THEN 'Differential' WHEN 'L' THEN 'Log'
            ELSE type END AS [Type], is_copy_only AS [Copy only],
       CAST(backup_size / 1048576.0 AS decimal(19,2)) AS [Size MB],
       has_backup_checksums AS [Checksums]
FROM msdb.dbo.backupset WHERE database_name = DB_NAME() AND backup_finish_date IS NOT NULL
ORDER BY backup_finish_date DESC, backup_set_id DESC;""",

    "SQL Server Agent jobs": """-- Server jobs and latest recorded job outcome. Requires Agent and access to msdb.
SELECT j.name AS [Job], j.enabled AS [Enabled], h.run_date AS [Date YYYYMMDD],
       h.run_time AS [Time HHMMSS],
       CASE h.run_status WHEN 0 THEN 'Failed' WHEN 1 THEN 'Succeeded' WHEN 2 THEN 'Retry'
            WHEN 3 THEN 'Canceled' WHEN 4 THEN 'In progress' ELSE 'Unknown' END AS [Outcome]
FROM msdb.dbo.sysjobs AS j
OUTER APPLY (SELECT TOP (1) run_date, run_time, run_status
             FROM msdb.dbo.sysjobhistory WHERE job_id = j.job_id AND step_id = 0
             ORDER BY instance_id DESC) AS h
ORDER BY j.name;""",

    "Running SQL Server Agent jobs": """-- Latest Agent session. After an unexpected stop, check Agent service status.
SELECT j.name AS [Job], a.start_execution_date AS [Started],
       DATEDIFF(minute, a.start_execution_date, GETDATE()) AS [Minutes],
       a.last_executed_step_id AS [Last executed step]
FROM msdb.dbo.sysjobactivity AS a
JOIN msdb.dbo.sysjobs AS j ON j.job_id = a.job_id
WHERE a.session_id = (SELECT MAX(session_id) FROM msdb.dbo.syssessions)
    AND a.start_execution_date IS NOT NULL AND a.stop_execution_date IS NULL
ORDER BY a.start_execution_date;""",
}


def _draft(warning, sql):
    commands = "\n".join("-- " + line for line in sql.splitlines())
    return ("-- Manual review required. Selected database: {database}\n"
            "-- " + warning + "\n"
            "-- Fill in every <placeholder> and uncomment only the intended SQL.\n" + commands)


TASKS = {
    "Back up database": _draft(
        "Use a new server-side path with enough space. COPY_ONLY preserves the differential base.",
        """BACKUP DATABASE {database}
TO DISK = N'<new backup file>'
WITH COPY_ONLY, CHECKSUM, STATS = 10;"""),
    "Back up database (differential)": _draft(
        "Confirm a compatible non-copy-only full backup exists. Use a new server-side file.",
        """BACKUP DATABASE {database}
TO DISK = N'<new differential backup file>'
WITH DIFFERENTIAL, CHECKSUM, STATS = 10;"""),
    "Back up transaction log": _draft(
        "Requires FULL or BULK_LOGGED and an established log chain. COPY_ONLY does not truncate the log.",
        """BACKUP LOG {database}
TO DISK = N'<new log backup file>'
WITH COPY_ONLY, CHECKSUM, STATS = 10;"""),
    "Verify backup": _draft(
        "Check the backup set position. VERIFYONLY cannot replace a test restore.",
        """RESTORE VERIFYONLY FROM DISK = N'<backup file>' WITH FILE = <set number>, CHECKSUM;"""),
    "Restore database to a new name": _draft(
        "Check FILELISTONLY first. Use a new database and unique paths for every file.",
        """USE [master];
RESTORE FILELISTONLY FROM DISK = N'<backup file>' WITH FILE = <set number>;
RESTORE DATABASE [<new database>] FROM DISK = N'<backup file>'
WITH FILE = <set number>,
     MOVE N'<logical data name>' TO N'<new data path>',
     MOVE N'<logical log name>' TO N'<new log path>', RECOVERY, STATS = 10;"""),
    "Shrink file": _draft(
        "Exceptional use only. Shrink can block, fragment indexes and trigger regrowth. Keep headroom.",
        """USE {database};
DBCC SHRINKFILE (N'<logical file name>', <target MB>);"""),
    "Shrink database": _draft(
        "Exceptional use only. Review every file, free space and blocking risk. Shrink fragments indexes.",
        "DBCC SHRINKDATABASE ({database}, <target free percent>);"),
    "Check database integrity": _draft(
        "Plan for high I/O, snapshot space and tempdb usage. No repair is requested.",
        "DBCC CHECKDB ({database}) WITH NO_INFOMSGS, ALL_ERRORMSGS;"),
    "Reorganize index": _draft(
        "Confirm a rowstore index with page locks enabled and allow for log growth.",
        """USE {database};
ALTER INDEX [<index>] ON [<schema>].[<table>] REORGANIZE;"""),
    "Rebuild index": _draft(
        "Offline rebuild can block table access. Check free space and log capacity first.",
        """USE {database};
ALTER INDEX [<index>] ON [<schema>].[<table>] REBUILD;"""),
    "Update statistics": _draft(
        "Review sampling needs and potential plan recompilations.",
        """USE {database};
UPDATE STATISTICS [<schema>].[<table>] [<statistics name>];"""),
    "Start SQL Server Agent job": _draft(
        "Server-wide action. Confirm job owner, steps, dependencies and current status.",
        "EXEC msdb.dbo.sp_start_job @job_name = N'<job name>';"),
    "Stop SQL Server Agent job": _draft(
        "Server-wide action. Stopping a job may leave partial work. Verify the step and recovery plan.",
        "EXEC msdb.dbo.sp_stop_job @job_name = N'<job name>';"),
    "Terminate session": _draft(
        "Server-wide action. Recheck session identity immediately. Rollback may take a long time.",
        "KILL <session id>;"),
}


def script(name, database):
    """Render editor text only. Keep database names on a single commented line."""
    if name in REPORTS:
        return REPORTS[name]
    template = TASKS[name]
    if (not isinstance(database, str) or not database.strip() or
            not database.isprintable()):
        raise ValueError("Choose a database with a printable, single-line name.")
    return template.replace("{database}", "[" + database.replace("]", "]]") + "]")
