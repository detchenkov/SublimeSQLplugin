# Release checklist

## Review the source

Keep `.no-sublime-package` in the archive. Windows must load the native pyodbc `.pyd` from disk. Python cannot import it directly from a zipped Sublime package.

- Include `LICENSE`, `THIRD_PARTY_NOTICES.md` and the upstream pyodbc license. Exclude all runtime DLLs.
- Confirm that the [Package Control entry](package-control.json) points to the public repository before submission.
- Review `git status --short`, `git diff --cached --stat` and the staged content. Exclude local settings, profiles, credentials, database exports and internal notes.
- Run the [offline tests and manual checks](ACCEPTANCE.md). Record the Windows, Sublime and ODBC versions and identify any skipped checks.
- Verify that the archive check loads the system copy of `msvcp140.dll`. Install the x64 Visual C++ Redistributable if needed.

## Reproduce the bundled extension

The prepared extension is checked in. To regenerate it on Windows x64 with Python 3.14, run these commands from the repository root.

```powershell
python -m pip download --only-binary=:all: --no-deps pyodbc==5.5.0 -d dist
python -B docs/prepare_pyodbc.py dist/pyodbc-5.5.0-cp314-cp314-win_amd64.whl
```

The script verifies the wheel SHA-256, restores the standard runtime import and copies only the extension and license. For upgrades, review the new wheel and update the hash, import name, notices and checks together.

## Build from the reviewed commit

Run these commands from the repository root on Windows x64 with Python 3.14.

```powershell
git archive --format=zip --prefix=SqlServerExplorer/ -o SqlServerExplorer.zip HEAD
python -B docs/check_archive.py SqlServerExplorer.zip
Get-FileHash SqlServerExplorer.zip -Algorithm SHA256
```

Extract the ZIP into a clean Sublime Packages directory. Restart Sublime and check that **SQL Server — Select Connection** offers only **Manage Connections**. Check that the README opens the bundled user guide.

## Publish

1. Finalize the [changelog](../CHANGELOG.md), rebuild from the final commit and confirm Windows CI passes on that commit.
2. Tag the tested commit with the release version, for example `0.1.0`. Attach the verified installation ZIP and checksum to the GitHub release. Include live testing limitations in the notes.
3. Follow the [Package Control submission guide](https://docs.sublimetext.io/guide/package-control/submitting.html). Submit the completed template to the [default channel](https://github.com/sublimehq/package_control_channel). Describe the Windows dependency, native binaries and optional shortcuts.
4. After acceptance, test Package Control installation and update the README.
