"""Conservative editor heuristics. SQL Server permissions remain authoritative."""
import re


_TOKEN = re.compile(r"--[^\r\n]*|/\*|\s+|[0-9]+|[\w@#$]+|.", re.S)
_COMMENT = re.compile(r"/\*|\*/")


def _tokens(sql):
    """Yield significant tokens and their source offsets, hiding quoted contents."""
    i = 0
    while i < len(sql):
        start = i
        match = _TOKEN.match(sql, i)
        token, i = match.group(), match.end()
        if token.isspace() or token.startswith("--") or token == "\ufeff":
            continue
        if token == "/*":
            depth = 1
            for delimiter in _COMMENT.finditer(sql, i):
                depth += 1 if delimiter.group() == "/*" else -1
                if not depth:
                    i = delimiter.end()
                    break
            else:
                raise ValueError("Unclosed comment")
            continue
        if token in ("'", '"', "["):
            end = "]" if token == "[" else token
            while True:
                i = sql.index(end, i) + 1
                if not sql.startswith(end, i):
                    break
                i += 1
            token = "<string>" if token == "'" else "<identifier>"
        yield token.upper(), start, i


_MODULE_HEADERS = {
    "procedures": ("PROC", "PROCEDURE"),
    "functions": ("FUNCTION",),
    "triggers": ("TRIGGER",),
    "views": ("VIEW",),
}


def definition_text(kind: str, text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if headers := _MODULE_HEADERS.get(kind):
        tokens = _tokens(text)
        try:
            verb, start, end = next(tokens)
            if verb in ("CREATE", "ALTER") and next(tokens)[0] in headers:
                return text[:start] + "CREATE OR ALTER" + text[end:]
        except (StopIteration, ValueError):
            pass
    return text


# Common statement starters when a T-SQL script omits semicolons. SET and
# FROM can belong to the pending UPDATE, and END can close a CASE expression.
_BOUNDARIES = frozenset("""
    ALTER BACKUP BEGIN BREAK COMMIT CREATE DBCC DECLARE DELETE EXEC EXECUTE
    IF INSERT MERGE PRINT RAISERROR RETURN ROLLBACK SELECT THROW UPDATE USE WHILE
""".split())


def _outer_words(sql):
    depth = 0
    for word, _, _ in _tokens(sql):
        if word == ")":
            depth = max(0, depth - 1)
        if not depth:
            yield word
        if word == "(":
            depth += 1


def confirmation_reason(batches):
    """Describe the first operation needing review in the submitted SQL."""
    for batch in batches:
        words = iter(_outer_words(batch["sql"]))
        previous = pending = None
        word = next(words, None)
        while word is not None:
            following = next(words, None)
            if pending and (word == ";" or word in _BOUNDARIES):
                return pending + " without WHERE"
            if word in ("DROP", "TRUNCATE"):
                return word
            if word == "WHERE":
                pending = None
            elif word in ("UPDATE", "DELETE"):
                # Skip foreign key actions, trigger events, UPDATE(column),
                # cursor declarations and statistics maintenance.
                if not (previous in ("FOR", "AFTER", "OF", ",")
                        or (previous == "ON" and following in ("CASCADE", "SET", "NO"))
                        or (word == "UPDATE" and following in ("(", "STATISTICS"))):
                    pending = word
            previous, word = word, following
        if pending:
            return pending + " without WHERE"
    return None
