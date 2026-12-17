"""Bound displayed data across the entire run while draining every result."""
from ..core.protocol import MAX_FRAME, encode
from ..core.results import cell, render


class WideRow(ValueError):
    pass


class Budget:
    def __init__(self, limits, run_id, header=""):
        self.run_id = run_id
        self.rows = limits["rows"]
        self.cell_chars = limits["cellChars"]
        # Reserve space for one sanitised diagnostic plus the terminal summary.
        self.remaining = max(0, limits["bytes"] - len(header.encode()) - 512)
        self.displayed = 0
        self.truncated = False
        self.exhausted = False

    def value(self, value):
        if value is None:
            return None
        if isinstance(value, (bytes, bytearray, memoryview)):
            value = f"<{len(value)} bytes>"
        text = str(value)
        if len(text) <= self.cell_chars and len(cell(text)) <= self.cell_chars:
            return text
        self.truncated = True
        remaining = self.cell_chars - 1
        end = 0
        for ch in text:
            remaining -= 2 if ch in "\\\t\r\n\0" else 1
            if remaining < 0:
                break
            end += 1
        return text[:end] + "…"

    def frame_size(self, kind, **fields):
        try:
            return len(encode(dict(v=1, id=self.run_id, type=kind, **fields)))
        except ValueError:
            raise WideRow("Single row or heading exceeds 256 KiB.") from None

    def reserve(self, size):
        if self.exhausted or size > self.remaining:
            self.truncated = self.exhausted = True
            return False
        self.remaining -= size
        return True

    def send(self, emit, kind, **fields):
        if self.exhausted:
            return False
        self.frame_size(kind, **fields)
        if self.reserve(len(render(dict(type=kind, **fields)).encode())):
            emit(kind, **fields)
            return True
        return False


def stream_result(cursor, batch, set_index, budget, emit, cancel=None):
    meta = dict(batch=batch, set=set_index)
    visible = budget.displayed < budget.rows and not budget.exhausted
    if visible:
        names = [budget.value(col[0] or "") for col in cursor.description]
        visible = budget.send(emit, "columns", names=names, **meta)
    else:
        budget.truncated = True

    while True:
        if cancel:
            cancel.check()
        rows = cursor.fetchmany(50)
        if not rows:
            break
        if not visible:
            continue
        chunk = []
        empty = budget.frame_size("rows", values=[], **meta)
        size = empty
        for row in rows:
            if budget.displayed >= budget.rows:
                budget.truncated = True
                visible = False
                break
            values = [budget.value(v) for v in row]
            # Encoding a singleton also rejects a row too wide to transmit alone.
            extra = budget.frame_size("rows", values=[values], **meta) - empty
            if not budget.reserve(len(render(dict(type="rows", values=[values])).encode())):
                visible = False
                break
            if chunk and size + 1 + extra > MAX_FRAME:
                emit("rows", values=chunk, **meta)
                chunk = []
                size = empty
            size += extra + bool(chunk)
            chunk.append(values)
            budget.displayed += 1
        if chunk:
            emit("rows", values=chunk, **meta)
