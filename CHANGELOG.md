# Changelog

## 0.1.0 (unreleased)

First public release candidate for Windows x64 and Sublime Text 4205 or newer.

- Use the installed x64 Visual C++ runtime. The package no longer includes a Microsoft runtime DLL.
- Run selected T-SQL or a whole buffer with GO batch support, cancellation and error navigation.
- Browse SQL Server objects by schema and prefix, open procedure definitions and inspect wrapped row details.
- Manage connection profiles with Windows, SQL Server or Microsoft Entra interactive authentication. Store SQL logins in Windows Credential Manager.
- Review 17 reports and 14 maintenance drafts. Live execution uses autocommit and requires an explicit opt-in.
- Use Sublime’s embedded Python and bundled pyodbc for background queries and catalog lookups. Editor shortcuts are disabled by default.
