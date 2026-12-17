"""Translate only known ODBC diagnostics. Driver text can contain credentials."""
import re


def sqlstate(exc):
    value = exc.args[0] if exc.args else None
    return value if isinstance(value, str) and re.fullmatch(r"[A-Z0-9]{5}", value) else ""


class InteractiveBusy(Exception):
    pass


def login_message(exc, profile=None):
    if isinstance(exc, InteractiveBusy):
        return "Microsoft sign-in is already in progress. Finish or close that dialog and retry."
    interactive = profile and profile.get("authentication") == "azure_mfa"
    if interactive and sqlstate(exc) == "HY008":
        return "Microsoft sign-in cancelled."
    if isinstance(exc, ImportError):
        return "Cannot load bundled pyodbc. Check the unpacked package, install or repair the x64 Visual C++ Redistributable and restart Sublime."
    # ODBC can report a general authentication error alongside a more specific cause.
    codes = {code for part in exc.args[1:] if isinstance(part, str)
             for code in re.findall(r"\((-?\d+)\)", part)}
    for code, reason in (
        ("4060", "Cannot open the requested database. Check its name, availability and login access."),
        ("4064", "Cannot open the login's default database. Check its availability and permissions."),
        ("18470", "The login is disabled. Contact the database administrator."),
        ("18487", "The login password has expired."),
        ("18488", "The password must be changed before signing in."),
        ("18456", "Login rejected. Check the SQL Server error log for the reason and state."),
        ("-2146893019", "The TLS certificate chain is not trusted. Check the issuing authority."),
    ):
        if code in codes:
            return f"Login failed ({code}). {reason}"
    if interactive:
        return "Microsoft Entra sign-in failed or was cancelled. Check driver, account, access and certificate."
    return "Login failed. Check driver, access, server and certificate trust."
