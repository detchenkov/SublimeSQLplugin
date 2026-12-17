"""Recognise client control lines without rewriting the SQL."""
import re


def split_batches(sql: str, first_line: int) -> list[dict]:
    batches = []
    start = 0
    line = first_line
    quote = ""
    depth = 0

    def append(end):
        chunk = sql[start:end]
        if chunk.strip():
            batches.append({"line": line, "sql": chunk})

    # Only LF ends a line in the editor. Keep CRLF intact inside each batch.
    offset = 0
    for number, raw in enumerate(sql.split("\n"), first_line):
        if not (quote or depth):
            control = raw.strip()
            if re.fullmatch(r"GO(?:\s*--.*)?", control, re.I):
                append(offset)
                start = offset + len(raw) + 1
                line = number + 1
                offset = start
                continue
            if re.match(r"GO\b|:|!!", control, re.I):
                raise ValueError(f"Unsupported batch control on line {number}.")

        i = 0
        while i < len(raw):
            pair = raw[i:i+2]
            char = raw[i]
            if quote:
                if char == quote:
                    if pair == quote * 2:
                        i += 1
                    else:
                        quote = ""
            elif pair == "/*":
                depth += 1
                i += 1
            elif depth:
                if pair == "*/":
                    depth -= 1
                    i += 1
            elif pair == "--":
                break
            elif char in "'\"[":
                quote = "]" if char == "[" else char
            i += 1
        offset += len(raw) + 1

    if quote or depth:
        raise ValueError("Unterminated quote, identifier or block comment.")
    append(len(sql))
    return batches
