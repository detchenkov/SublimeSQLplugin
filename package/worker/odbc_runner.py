"""One authenticated connection per request. Never echo driver text."""
from threading import Lock
from contextlib import ExitStack, closing

from ..core.results import heading
from .cancellation import Cancellation
from .credentials import CredentialUnavailable, credential_message, read_login
from .diagnostics import InteractiveBusy, login_message, sqlstate
from .stream import Budget, WideRow, stream_result
from ..core.profiles import validate_profile


_interactive_login = Lock()


def quoted(value):
    return "{" + value.replace("}", "}}") + "}"


def connect(profile, limits):
    from ..vendor import pyodbc

    p = validate_profile(profile)
    if p["driver"] not in pyodbc.drivers():
        raise ValueError("Selected Microsoft ODBC driver is unavailable.")
    if p["authentication"] == "sql":
        username, password = read_login(p)
        auth = f"UID={quoted(username)};PWD={quoted(password)};"
    elif p["authentication"] == "azure_mfa":
        auth = "Authentication=ActiveDirectoryInteractive;"
        if "username" in p:
            auth += f"UID={quoted(p['username'])};"
    else:
        auth = "Trusted_Connection=yes;"
    trust = "yes" if p.get("trust_server_certificate") is True else "no"
    connection_string = (f"DRIVER={quoted(p['driver'])};SERVER={quoted(p['server'])};"
                         f"DATABASE={quoted(p['database'])};"
                         f"{auth}Encrypt=yes;TrustServerCertificate={trust};")
    options = dict(autocommit=True, timeout=limits["loginSeconds"])
    if p["authentication"] != "azure_mfa":
        return pyodbc.connect(connection_string, **options)
    # A native sign-in dialog may outlive the editor's cancellation or deadline.
    if not _interactive_login.acquire(blocking=False):
        raise InteractiveBusy()
    try:
        return pyodbc.connect(connection_string, **options)
    finally:
        _interactive_login.release()


def execute(request, connection_factory, emit, cancel=None):
    cancel = cancel or Cancellation()
    limits = request["limits"]
    budget = Budget(limits, request["id"], heading(request["profile"]))
    batch = 1
    completed = 0
    phase = "Login"
    status = "ok"
    try:
        with ExitStack() as stack:
            conn = stack.enter_context(closing(connection_factory(request["profile"], limits)))
            conn.timeout = limits["querySeconds"]
            cursor = stack.enter_context(cancel.cursor(conn))
            phase = "Execution"
            for batch, item in enumerate(request["batches"], 1):
                cancel.check()
                cursor.execute(item["sql"])
                index = 0
                while True:
                    if cursor.description is not None:
                        index += 1
                        stream_result(cursor, batch, index, budget, emit, cancel)
                    elif cursor.rowcount >= 0:
                        budget.send(emit, "count", batch=batch, affected=cursor.rowcount)
                    if getattr(cursor, "messages", None):
                        budget.send(emit, "message", batch=batch,
                                    text="Server diagnostics received. Details withheld.")
                    cancel.check()
                    if not cursor.nextset():
                        break
                completed = batch
    except Exception as exc:
        status = "error"
        state = sqlstate(exc)
        if isinstance(exc, CredentialUnavailable):
            text = credential_message(request["profile"])
        elif phase == "Login":
            text = login_message(exc, request["profile"])
        else:
            text = (f"Execution failed. {completed} completed batch(es). "
                    "Earlier changes may persist. Current outcome unknown.")
        if isinstance(exc, WideRow):
            text = f"{exc} {text}"
        emit("error", batch=batch, sqlstate=state, text=text)
    return status, budget.displayed, budget.truncated
