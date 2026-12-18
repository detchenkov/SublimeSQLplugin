# Changelog

## 0.1.3

- Keep generated SQL out of the Explorer group when another group is available. Defer layout cleanup until tab closure finishes.
- Open function, view and trigger definitions with `CREATE OR ALTER` like procedures.
- Limit execution confirmations to DROP, TRUNCATE and UPDATE or DELETE without WHERE. Remove the extra database-name prompt in DBA tabs.

## 0.1.2

- Allow production connections and custom environment labels in Manage Connections and user settings.

## 0.1.1

- Align settings, menu labels and key binding paths with Package Control conventions. Existing user settings migrate on startup unless the new file already exists.
- Open Windows Credential Manager without flashing a console window.

## 0.1.0

Initial release for Windows x64 and Sublime Text 4205 or newer.

- Use the installed x64 Visual C++ runtime. The package no longer includes a Microsoft runtime DLL.
- Run selected T-SQL or a whole buffer with GO batch support, cancellation and error navigation.
- Browse SQL Server objects by schema and prefix, open procedure definitions and inspect wrapped row details.
- Manage connection profiles with Windows, SQL Server or Microsoft Entra interactive authentication. Store SQL logins in Windows Credential Manager.
- Review 17 reports and 14 maintenance drafts. Live execution uses autocommit and requires an explicit opt-in.
- Use Sublime’s embedded Python and bundled pyodbc for background queries and catalog lookups. Editor shortcuts are disabled by default.
