# SQL Server Explorer user guide

[Install and run your first query](README.md#install)

## Run a script

Standalone `GO` lines split batches. Repeat counts, sqlcmd directives and shell escapes are unsupported. Running a query does not save the file.

Check the target in the status bar before choosing **Run**. The editor asks once if any submitted batch contains `DROP`, `TRUNCATE`, or an `UPDATE` or `DELETE` without its own top-level `WHERE`. Choose **Go Back** to cancel the whole run. A filter inside a subquery does not count.

Other scripts run immediately, including procedure calls and DBA tasks. The check scans SQL text. It cannot inspect dynamic SQL strings or stored procedure calls, and `WHERE 1=1` still counts as a filter. Enforce permissions on SQL Server.

**Autocommit is enabled.** Statements can persist after later errors. Each run has one session across batches, so local temporary tables survive `GO` but disappear between runs. Execution stops at the first error. No retries.

**SQL Server — Cancel** requests cancellation. Cancellation, timeout or lost connectivity cannot establish rollback or a server-side stop. Check the outcome before rerunning writes. **SQL Server — Go to Error** visits the source if unchanged. Without a reliable offset it marks the failed batch start. Raw driver messages are withheld to avoid leaking SQL or credentials. SQLSTATE is included where available.

### Result and time limits

The limits are 5 seconds for login (120 for Entra), 30 seconds per query, 90 seconds overall (210 for Entra), 1,000 displayed rows, 2 MiB of rendered output and 4,096 displayed characters per cell. Extra rows are drained. A driver may allocate a large value before truncation. An individual row larger than a 256 KiB frame stops execution with a diagnostic. Results remain in the editor. The plugin does not write them to disk.

### Execution and cancellation

Queries and Object Explorer use background threads in Sublime’s Python plugin host. Results arrive in small batches on the editor thread. Each request opens its own connection. A native driver crash can affect other plugins sharing the host.

Cancel and the request deadline stop displaying new results, request cancellation of the current ODBC statement and skip remaining batches. If the driver hangs, its thread may remain until the driver returns or the plugin host exits. Up to eight database requests can remain outstanding across windows, including stalled calls.

## Keyboard and Object Explorer

Editor shortcuts are opt-in. Open **Preferences → Package Settings → SqlServerExplorer → Settings** and merge the desired flags into the right pane. F6 overrides spell check in SQL tabs. All examples below assume the corresponding shortcuts are enabled.

```json
{
    "bind_f5": true,
    "bind_shift_f5": true,
    "bind_f6": true,
    "bind_ctrl_shift_f5": true,
    "bind_ctrl_k_ctrl_e": true
}
```

| Optional shortcut | Action |
|---|---|
| Ctrl+K, then Ctrl+E | Open or focus Object Explorer. Repeat while focused to close. |
| F5 | Run the selected SQL or buffer |
| Shift+F5 | Cancel the current query or catalog request |
| F6 | Move focus between the editor and results without hiding the panel |
| Ctrl+Shift+F5 | Choose a report |

Results use aligned columns with previews up to 40 characters wide. Press **F6**, move with the arrow keys and press **Enter** for **Show Row Details**. Each fetched value appears under its column name with wrapping and line breaks. **Esc** returns to the grid. A preview ellipsis may hide text available in details. The plugin's 4,096-character limit still applies.

The Command Palette exposes all actions under **SQL Server**. Ctrl+R for Toggle Results and F8 for Object Explorer are opt-in via `bind_ctrl_r` and `bind_f8`. See [all settings](SqlServerExplorer.sublime-settings).

## Browse objects

Choose **Object Explorer** and select a profile. This opens a read-only pane on the left. Use ↑ and ↓ to move, Enter to open or collapse, → to expand or descend, ← to collapse or go up, and Esc to return to the editor. Press **G** to toggle prefix grouping, **R** to reload the selected type, or **/** to filter loaded names and schemas. Submit an empty filter to clear it. Select the connection or database row to switch targets.

Each type loads independently in pages of 1,000 by default, with **Load more** for additional pages. A plus sign marks partial counts. Filtering searches loaded pages only. Catalog reads run immediately. Set `object_explorer.page_size` to an integer from 1 to 5,000 in the settings below. Press **R** to reload a type after changing it. Closing a branch keeps its data until refresh, target change or explorer close. The explorer remembers schema and prefix choices as hashes in the User explorer-state settings. Restarting never connects automatically.

Choose a leaf for actions such as copying its qualified name, showing a definition or opening a TOP (100), columns, indexes, triggers or dependencies query. Generated scripts and opened SQL files default to T-SQL. Procedure, function, trigger and view definitions open with `CREATE OR ALTER` and normalized line breaks in a new tab. Nothing runs automatically. Generated tabs are tied to the source target. Edits enable Sublime's ordinary save behavior.

### Grouping

Each object type contains schemas, then **one** prefix folder level, then full names. Both `p_pro_customer_insert` and `p_pro_customer_update` belong directly to `p_pro`. Names without a matching prefix go under **Ungrouped**. Tables use one component by default. Other types use two. Add this fragment to user settings and reopen the explorer to customize it.

```json
{
    "object_explorer": {
        "page_size": 1000,
        "group_by_schema": true,
        "group_by_prefix": true,
        "grouping": {
            "tables": {"separator": "_", "depth": 1},
            "procedures": {"separator": "_", "depth": 2},
            "views": {"pattern": "^([A-Za-z]+_[A-Za-z]+)_"}
        }
    }
}
```

A pattern uses its first capture group or the entire match if no group is present. Use simple anchored patterns. Depth counts name components, not nested folders.

## Reports and DBA tasks

**Reports** opens editable SQL. Review the query, then choose **Run** with one caret. Run it again to refresh. The 17 built-in reports cover health, space, index usage and fragmentation, missing and unused indexes, blocking, open transactions, CPU, logical reads, memory, waits, backup history and Agent jobs. **Sort Report** sorts the last unedited report's displayed rows. **Copy Report as CSV** copies displayed data to the clipboard and prefixes formula-like cells with an apostrophe. No file is written.

These are original T-SQL reports, independent of SSMS. Some require server-level visibility or msdb access. Usage counters can reset after startup. Treat index suggestions as leads to investigate. Fragmentation scans can add load.

**DBA Tasks** offers 14 fully commented review drafts, including full, differential and log backup, verification, restore to a new name, file or database shrink, integrity checks, index and statistics maintenance, session termination and Agent job controls. Inspect the SQL, resolve placeholders and understand the server paths, permissions, downtime and recovery consequences before uncommenting any statement. A script can reference other databases or change context. Shrinking can cause blocking and fragmentation. For long-running administration use a tool appropriate for the job. The plugin's standard timeouts apply, and a client timeout does not establish a server-side stop.

## Configure a profile manually

Open **Preferences → Package Settings → SqlServerExplorer → Settings**. In the user pane, add this object to the `profiles` array. Replace the example values locally and set `enable_live` to `true` when ready.

```json
{
    "id": "Development",
    "environment": "test",
    "server": "sql.example.invalid",
    "database": "Example",
    "authentication": "windows",
    "driver": "ODBC Driver 18 for SQL Server"
}
```

For Entra profiles set `"authentication": "azure_mfa"`. The optional `"username": "user@example.invalid"` is a sign-in hint saved in plain text. Omit it to use the Driver 18 account picker. The plugin never stores Entra passwords or tokens. Each request opens a connection, so the driver may prompt again depending on its token cache. Only one interactive login can run at a time in the plugin host. After cancelling in Sublime, close any remaining Microsoft dialog before retrying.

Enter any nonempty environment label, such as `production`, `prod` or `qa`. The plugin displays it in uppercase. A label cannot enforce permissions or verify the actual server.

For Windows integrated sign-in use `"authentication": "windows"`. For SQL Server sign-in set `"authentication": "sql"`. In **Control Panel → Credential Manager → Windows Credentials → Add a generic credential**, use the target `SublimeSqlServer/<id>/<server>` with the exact profile values, for example `SublimeSqlServer/Development/sql.example.invalid`. Enter the SQL username and password there. The database thread reads the matching entry. To change the password update that entry. Never put either SQL credential in settings.

### Troubleshoot login and certificate errors

Connections always use encryption and verify the server certificate by default. For login errors, verify the installed driver, server name, database access and Windows identity. For certificate errors, use a hostname covered by the server certificate and have the administrator fix the certificate chain or trust store. For an explicitly approved non-production exception, add `"trust_server_certificate": true` to that profile only. This matches the SSMS Trust server certificate option. Traffic is encrypted, but an impersonating server could receive your login. The preview and target label warn when verification is off. Remove the setting or set it to false to restore verification. There is no automatic retry with weaker settings.
