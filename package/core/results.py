"""Worker byte accounting and shared diagnostic formatting."""
from .profiles import label


def heading(profile):
    return label(profile) + " • autocommit\n\n"


def cell(value):
    if value is None:
        return "NULL"
    if value in ("", "NULL"):
        return f'"{value}"'
    return (value.replace("\\", "\\\\").replace("\t", "\\t").replace("\r", "\\r")
            .replace("\n", "\\n").replace("\0", "\\0"))


def render(event):
    kind = event["type"]
    if kind == "columns":
        return (f"\nBatch {event['batch']} • Result {event['set']}\n"
                + "\t".join(map(cell, event["names"])) + "\n")
    if kind == "rows":
        return "".join("\t".join(map(cell, row)) + "\n" for row in event["values"])
    if kind == "count":
        return f"Batch {event['batch']} • {event['affected']} row(s) affected\n"
    if kind == "error":
        state = f" [{event['sqlstate']}]" if event["sqlstate"] else ""
        line = f" • source line {event['source_line']}" if "source_line" in event else ""
        return f"\nBatch {event['batch']}{line}{state} • {event['text']}\n"
    if kind == "message":
        return f"Batch {event['batch']} • {cell(event['text'])}\n"
    status = event["status"]
    summary = f"\n{status} • {event['displayed']} row(s) displayed • {event['elapsedMs']} ms\n"
    if event["truncated"]:
        summary += "Output truncated. Some values, rows or results were omitted.\n"
    if status in ("timeout", "failed", "cancelled"):
        summary += "Stopped waiting. Server outcome unknown. Changes may persist.\n"
    return summary


def error_location(snapshot, event):
    """Return a one-based buffer line only for an unchanged batch-relative position."""
    if snapshot["revision"] != snapshot["current_revision"] or event.get("procedure"):
        return None
    batch = event.get("batch", 0)
    if not 1 <= batch <= len(snapshot["batches"]):
        return None
    item = snapshot["batches"][batch - 1]
    line = event.get("line")
    if type(line) is int and 1 <= line <= 1 + item["sql"].removesuffix("\n").count("\n"):
        return item["line"] + line - 1
    return None
