import json

MAX_FRAME = 256 * 1024


def encode(event: dict) -> bytes:
    data = (json.dumps(event, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n").encode()
    if len(data) > MAX_FRAME:
        raise ValueError("Protocol frame exceeds 256 KiB.")
    return data


def integer(value, minimum=1):
    return type(value) is int and value >= minimum


def decode(frame: bytes, run_id: str) -> dict:
    if len(frame) > MAX_FRAME or not frame.endswith(b"\n"):
        raise ValueError("Oversized or incomplete frame.")
    event = json.loads(frame.decode("utf-8"))
    if (not isinstance(event, dict) or type(event.get("v")) is not int or event["v"] != 1
            or event.get("id") != run_id):
        raise ValueError("Unexpected protocol version or run ID.")
    kind = event.get("type")
    if kind == "done":
        valid = (event.get("status") in ("ok", "error") and integer(event.get("displayed"), 0)
                 and integer(event.get("elapsedMs"), 0) and type(event.get("truncated")) is bool)
    elif kind == "columns":
        names = event.get("names")
        valid = (integer(event.get("set")) and isinstance(names, list) and names
                 and all(isinstance(n, str) for n in names))
    elif kind == "rows":
        rows = event.get("values")
        valid = (integer(event.get("set")) and isinstance(rows, list) and 1 <= len(rows) <= 50
                 and all(isinstance(row, list) and row
                         and all(cell is None or isinstance(cell, str) for cell in row) for row in rows))
    elif kind == "count":
        valid = integer(event.get("affected"), -1)
    elif kind in ("message", "error"):
        valid = isinstance(event.get("text"), str)
        if kind == "error":
            valid = (valid and isinstance(event.get("sqlstate"), str)
                     and ("line" not in event or integer(event["line"])))
    else:
        valid = False
    if not valid or (kind != "done" and not integer(event.get("batch"))):
        raise ValueError("Invalid worker event.")
    return event
