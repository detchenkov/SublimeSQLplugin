"""Fixed, paginated SQL Server metadata reads. No editor SQL is accepted."""
from contextlib import closing

from ..core.catalog import PAGE_SIZE
from ..core.request import LIMITS
from .cancellation import Cancellation
from .credentials import CredentialUnavailable, credential_message
from .diagnostics import login_message, sqlstate


_TYPES = {"tables": ("U",), "views": ("V",), "procedures": ("P", "PC"),
          "functions": ("FN", "IF", "TF", "FS", "FT", "AF"), "triggers": ("TR", "TA")}
_PAGE = " OFFSET ? ROWS FETCH NEXT ? ROWS ONLY"


def _read(cursor, kind, oid, offset, size, byte_limit, cancel):
    cancel.check()
    if kind == "databases":
        cursor.execute("SELECT name FROM sys.databases ORDER BY name, database_id" + _PAGE,
                       offset, size + 1)
    else:
        types = _TYPES[kind]
        markers = ", ".join("?" for _ in types)
        where = f" WHERE o.is_ms_shipped = 0 AND o.type IN ({markers})"
        if oid is not None:
            # Bound the ODBC allocation too, before returning nvarchar(max).
            cursor.execute("SELECT CASE WHEN DATALENGTH(m.definition) <= ? THEN m.definition END "
                           "FROM sys.objects AS o JOIN sys.sql_modules AS m ON m.object_id = o.object_id"
                           + where + " AND o.object_id = ?", byte_limit * 2, *types, oid)
            cancel.check()
            record = cursor.fetchone()
            return record[0] if record else None
        cursor.execute("SELECT o.object_id, s.name, o.name FROM sys.objects AS o "
                       "JOIN sys.schemas AS s ON s.schema_id = o.schema_id" + where
                       + " ORDER BY s.name, o.name, o.object_id" + _PAGE, *types, offset, size + 1)
    records = []
    while len(records) <= size:
        cancel.check()
        chunk = cursor.fetchmany(min(50, size + 1 - len(records)))
        if not chunk:
            break
        records.extend(chunk)
    return records


def catalog(request, connection_factory, emit, cancel=None):
    cancel = cancel or Cancellation()
    limits = request["limits"]
    size = request.get("page_size", PAGE_SIZE)
    # Honor explicitly reduced budgets while keeping query and catalog defaults independent.
    if limits["rows"] < LIMITS["rows"]:
        size = min(size, limits["rows"])
    kind, oid, offset = request["kind"], request.get("object_id"), request["offset"]
    connected = False
    try:
        with closing(connection_factory(request["profile"], limits)) as conn:
            connected = True
            conn.timeout = limits["querySeconds"]
            with cancel.cursor(conn) as cursor:
                data = _read(cursor, kind, oid, offset, size, limits["bytes"], cancel)
    except CredentialUnavailable:
        emit("error", batch=1, sqlstate="", text=credential_message(request["profile"]))
        return "error", 0, False
    except Exception as exc:
        text = "Catalog read failed. Check connection and access." if connected else login_message(exc, request["profile"])
        emit("error", batch=1, sqlstate=sqlstate(exc), text=text)
        return "error", 0, False

    if oid is not None:
        width = limits["cellChars"]
        if not data or len(data) > width * limits["rows"] or len(data.encode()) > limits["bytes"]:
            emit("error", batch=1, sqlstate="",
                 text="Definition unavailable, encrypted or too large. Check VIEW DEFINITION access.")
            return "error", 0, False
        names = ["definition"]
        values = [[data[i:i + width]] for i in range(0, len(data), width)]
        more = False
    else:
        names = ["name"] if kind == "databases" else ["object_id", "schema", "name"]
        values = []
        remaining = limits["bytes"]
        for record in data[:size]:
            row = [str(cell) for cell in record]
            remaining -= sum(len(cell.encode()) for cell in row)
            if remaining < 0 and values:
                break
            if remaining < 0 or any(len(cell) > limits["cellChars"] for cell in row):
                emit("error", batch=1, sqlstate="", text="Catalog row exceeds the display limits.")
                return "error", 0, False
            values.append(row)
        more = len(data) > len(values)
    emit("columns", batch=1, set=1, names=names)
    # A definition chunk can expand sixfold under JSON escaping.
    step = 1 if oid is not None else 50
    for i in range(0, len(values), step):
        emit("rows", batch=1, set=1, values=values[i:i + step])
    return "ok", len(values), more
