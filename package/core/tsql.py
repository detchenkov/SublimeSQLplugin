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


def definition_text(kind: str, text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if kind == "procedures":
        tokens = _tokens(text)
        try:
            verb, start, end = next(tokens)
            if verb in ("CREATE", "ALTER") and next(tokens)[0] in ("PROC", "PROCEDURE"):
                return text[:start] + "CREATE OR ALTER" + text[end:]
        except (StopIteration, ValueError):
            pass
    return text


# T-SQL allows a new command without a semicolon. Check the entire statement,
# including nested queries, before accepting its opening SELECT or CTE.
_COMMANDS = frozenset("""
    ALTER BACKUP BEGIN BREAK BULK CALL CHECKPOINT CLOSE COMMIT CONTINUE CONVERSATION CREATE DBCC
    DEALLOCATE DECLARE DELETE DENY DISABLE DISK DROP DUMP ENABLE EXEC EXECUTE GO GOTO
    GRANT IF INSERT INTO KILL LOAD MERGE MOVE OPEN OPENDATASOURCE OPENQUERY
    OPENROWSET PRINT RAISERROR READTEXT RECEIVE RECONFIGURE RESTORE RETURN REVERT
    REVOKE ROLLBACK SAVE SEND SET SETUSER SHUTDOWN THROW TRUNCATE UPDATE
    UPDATETEXT USE WAITFOR WHILE WRITETEXT
""".split())


def _select(tokens):
    depth = 0
    groups = {}
    for i, word in enumerate(tokens):
        if word in _COMMANDS or word == "\x00":
            return False
        if word == "SELECT" and (i + 1 == len(tokens) or tokens[i+1] in (")", "FROM", "SELECT")):
            return False
        if word == "NEXT" and tokens[i+1:i+3] == ["VALUE", "FOR"]:
            return False
        if word == "FETCH" and (not i or tokens[i-1] not in ("ROW", "ROWS")):
            return False
        if word == "(":
            if not depth:
                start = i
            depth += 1
        elif word == ")":
            depth -= 1
            if depth < 0:
                return False
            if not depth:
                groups[start] = i
    if depth:
        return False

    i = 0
    if tokens[0] == "WITH":
        # WITH name [(columns)] AS (SELECT ...), ... SELECT ...
        while True:
            i += 2
            if i in groups:
                i = groups[i] + 1
            if tokens[i:i+3] != ["AS", "(", "SELECT"] or i + 1 not in groups:
                return False
            i = groups[i + 1] + 1
            if tokens[i:i+1] != [","]:
                break
    return i < len(tokens) and tokens[i] == "SELECT"


def _statements(sql):
    statement = []
    for word, _, _ in _tokens(sql):
        if word != ";":
            statement.append(word)
        elif statement:
            yield statement
            statement = []
    if statement:
        yield statement


def is_read_only(batches: list[dict]) -> bool:
    seen = False
    try:
        for batch in batches:
            for statement in _statements(batch["sql"]):
                if not _select(statement):
                    return False
                seen = True
    except ValueError:
        return False
    return seen
