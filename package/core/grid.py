"""Streaming grid with a separate budget for the formatted panel."""
from unicodedata import combining, east_asian_width

from .request import LIMITS
from .results import cell, render


def fit(value, limit):
    text = cell(value)
    if text.isascii():
        return (text, len(text)) if len(text) <= limit else (text[:limit-1] + "…", limit)
    width = 0
    cut = 0
    for i, char in enumerate(text):
        width += 0 if combining(char) else 2 if east_asian_width(char) in "WF" else 1
        if width < limit:
            cut, prior = i + 1, width
        if width > limit:
            return text[:cut] + "…", prior + 1 if cut else 1
    return text, width


class Grid:
    def __init__(self, header, budget=LIMITS["bytes"]):
        self.header = header
        self.remaining = budget - len(header.encode()) - 512
        self.line = header.count("\n")
        self.pending = None
        self.rows = {}
        self.clipped = False
        self.first_row = None

    @property
    def displayed(self):
        return len(self.rows)

    def details(self, line):
        if line not in self.rows:
            return None
        title, names, values = self.rows[line]
        parts = [title + "   •   Esc to return"]
        for n, (name, value) in enumerate(zip(names, values), 1):
            text = cell(value) if value in (None, "", "NULL") else value.replace("\0", "\\0")
            parts.append(f"{n}. {cell(name)}\n{text}")
        return "\n\n".join(parts).replace("\r\n", "\n").replace("\r", "\n") + "\n"

    def format_row(self, values):
        parts = []
        for value, width in zip(values, self.widths):
            text, size = fit(value, width)
            parts.append(text + " " * (width - size))
        return " │ ".join(parts).rstrip() + "\n"

    def begin(self, sample):
        event, self.pending = self.pending, None
        self.names = event["names"]
        self.title = f"Batch {event['batch']} • Result {event['set']}"
        self.number = 0
        self.widths = [max(8, fit(name, 40)[1]) for name in self.names]
        for row in sample:
            for i, value in enumerate(row):
                self.widths[i] = max(self.widths[i], fit(value, 40)[1])
        return ("\n" + self.title + "   •   Enter for row details\n" + self.format_row(self.names)
                + "─┼─".join("─" * w for w in self.widths) + "\n")

    def take(self, text):
        size = len(text.encode())
        if self.clipped or size > self.remaining:
            self.clipped = True
            return ""
        self.remaining -= size
        self.line += text.count("\n")
        return text

    def feed(self, event):
        kind = event["type"]
        output = []
        if self.pending and not self.clipped:
            output.append(self.take(self.begin(event.get("values", []))))
        if kind == "done":
            output.append(render(dict(event, displayed=self.displayed,
                                      truncated=self.clipped or event["truncated"])))
        elif kind == "columns":
            self.pending = event
        elif kind == "rows":
            for row in event["values"]:
                if self.clipped:
                    break
                line = self.line
                text = self.take(self.format_row(row))
                if text:
                    self.number += 1
                    if self.first_row is None:
                        self.first_row = line
                    self.rows[line] = (f"{self.title} • Row {self.number}", self.names, row)
                    output.append(text)
        else:
            text = self.take(render(event))
            if not text and kind == "error":
                text = "\n" + render(event).encode()[:240].decode(errors="ignore") + "…\n"
            output.append(text)
        return "".join(output)
