"""Migrate the Windows user settings file without changing credential targets."""

SETTINGS = "SqlServerExplorer.sublime-settings"


def migrate_settings(user):
    old = user / "SublimeSqlServer.sublime-settings"
    new = user / SETTINGS
    if old.is_file() and not new.exists():
        # Windows rename preserves comments and refuses to replace an existing file.
        old.rename(new)
