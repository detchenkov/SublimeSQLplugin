# SQL Server Explorer for Sublime Text

Run T-SQL, browse database objects and inspect results in Sublime Text on Windows.

**Live execution is experimental and disabled by default.** Production connections are supported. Verify the server and database before running SQL and use a least-privilege account. Autocommit is on, so earlier changes can persist if a later statement fails.

For [0.1.3](https://github.com/detchenkov/SublimeSQLplugin/releases/tag/0.1.3), all 102 tests passed locally, including four integration tests against a live SQL Server instance using `tempdb` and ODBC Driver 18. Windows CI and installation ZIP checks also passed. Installation with a clean profile and the full manual acceptance checklist remain unverified. An interactive session is still needed to confirm whether the native Sublime Text crash on tab close is resolved.

## Install

You need Windows x64, Sublime Text build 4205 or newer and Microsoft ODBC Driver 17 or 18 for SQL Server. Install or update the [Microsoft Visual C++ v14 Redistributable for x64](https://aka.ms/vs/17/release/vc_redist.x64.exe) and restart Sublime. Sublime supplies Python 3.14. The package includes pyodbc 5.5.0.

### Package Control

Once the package is listed, open the Command Palette, run **Package Control: Install Package** and choose **SqlServerExplorer**. Restart Sublime and follow [Connect](#connect). If you already installed a manual copy, remove it before switching to Package Control.

### Manual installation

1. Choose **Preferences → Browse Packages** in Sublime Text.
2. Extract the installation ZIP into that directory. Check that `SqlServerExplorer/SublimeSqlServer.py` and `SqlServerExplorer/.python-version` exist. Keep the package unpacked so Windows can load the driver.
3. Restart Sublime. Press **Ctrl+Shift+P** and type **SQL Server** to find the commands.

If installing from source, name the checkout folder `SqlServerExplorer`. Keep only one copy. On upgrade, the plugin renames the user settings file from `SublimeSqlServer.sublime-settings` to `SqlServerExplorer.sublime-settings` if the new file is absent. If both exist, the new file takes precedence. Windows Credential Manager entries keep their existing names. When upgrading from a version that used an external Python process, remove `helper_python` from your user settings.

## Connect

1. Open **SQL Server — Manage Connections** and choose **Add connection** or select an existing profile to edit it. Select each field and press Enter to change its value.
2. Enter a unique name, server or `server\instance`, and database. Choose Windows, SQL Server or Microsoft Entra ID (MFA) authentication, environment, installed ODBC driver and certificate policy. Verification is on by default.
3. For SQL authentication, choose **Copy credential target and open Windows Credential Manager**. In **Windows Credentials**, add a generic credential using the copied target and your SQL login. Changing the connection name or server changes that target. Update the Windows entry separately.
4. For **Microsoft Entra ID (MFA)**, use Driver 18 and optionally enter your sign-in name. Driver 17 requires version 17.1 or later and this plugin requires a name for all 17.x versions. Certificate verification stays enabled. Complete the Microsoft prompt when running SQL or browsing Object Explorer. Your organization determines when MFA is required.
5. Choose **Save and select**. On first use, confirm enabling live profiles. Saving does not execute SQL. Use **Select Connection** to switch profiles later.

Esc leaves the form without saving. **Remove saved connection** asks for confirmation and keeps Windows credentials. Windows using an edited or removed profile disconnect until you select a connection again. The window saving an edit selects the updated profile.

## Check your connection

Open a new SQL tab containing only this query.

```sql
SELECT DB_NAME() AS current_database;
```

Check the target in the status bar, then choose **SQL Server — Run**. Verify that the result matches the database you selected. Use **Select Connection** in each new window.

**A single caret runs the entire file.** Only `DROP`, `TRUNCATE`, and `UPDATE` or `DELETE` without a top-level `WHERE` trigger a [confirmation](GUIDE.md#run-a-script). Select one block to run only that text. Blank files, whitespace-only selections and multiple selections stop locally.

## Everyday commands

Find these commands under **SQL Server** in the Command Palette. Editor shortcuts are off by default.

| Command | What it does |
|---|---|
| Object Explorer | Browse schemas and objects. Catalog requests run as you browse. |
| Focus Results | Move to the grid. Use the arrow keys to select a row, Enter for details and Esc to return. |
| Reports | Open an editable report. Review the SQL before running it. |
| DBA Tasks | Open a commented maintenance script for review. |
| Go to Error | Jump to the failing line or batch in an unchanged file. |
| Cancel | Request cancellation. Check the server outcome before retrying a write. |

See the [user guide](GUIDE.md) for shortcuts, authentication settings, batch behavior, limits and troubleshooting.

## Remove

For a managed installation, run **Package Control: Remove Package** and choose **SqlServerExplorer**. For a manual installation, close Sublime and remove the `SqlServerExplorer` package directory. To erase local configuration, remove both current and legacy user settings files, explorer state and any dedicated entries in Windows Credential Manager.

## License

SQL Server Explorer is available under the [MIT license](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.md) for pyodbc and external dependencies.

## Development

A full source checkout includes `docs/ACCEPTANCE.md` for tests and `docs/RELEASING.md` for packaging. Run the offline suite with `python -B -m unittest discover -s tests -v` on Windows x64 with Python 3.14 and live testing disabled.
