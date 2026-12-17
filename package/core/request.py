from .batches import split_batches

from .profiles import AUTH_LABELS, certificate_notice, validate_profile
LIMITS = dict(rows=1000, bytes=2097152, cellChars=4096,
              loginSeconds=5, querySeconds=30, wallSeconds=90)


def request_limits(profile):
    if profile["authentication"] == "azure_mfa":
        return LIMITS | dict(loginSeconds=120, wallSeconds=210)
    return LIMITS.copy()


def capture(text: str, regions: list[tuple[int, int]]) -> tuple[str, int, str]:
    if len(regions) != 1:
        raise ValueError("Use one selection or one caret.")
    a, b = sorted(regions[0])
    if not 0 <= a <= b <= len(text):
        raise ValueError("Selection is outside the buffer.")
    if a == b:
        if not text.strip():
            raise ValueError("The buffer is blank.")
        return text, 1, "buffer"
    if not text[a:b].strip():
        raise ValueError("The selection is blank.")
    return text[a:b], text.count("\n", 0, a) + 1, "selection"


def build_request(run_id: str, profile: dict, text: str, regions: list) -> dict:
    if not profile:
        raise ValueError("Choose SQL Server — Select Connection first.")
    profile = validate_profile(profile)
    sql, line, _ = capture(text, regions)
    batches = split_batches(sql, line)
    if not batches:
        raise ValueError("No nonempty SQL batches.")
    return dict(v=1, id=run_id, op="execute", profile=profile,
                batches=batches, limits=request_limits(profile))


def preview(request: dict, scope: str, source_range=None) -> str:
    batches = request["batches"]
    last = batches[-1]
    first, end = source_range or (batches[0]["line"],
                                  last["line"] + last["sql"].removesuffix("\n").count("\n"))
    count = len(batches)
    p = request["profile"]
    login = AUTH_LABELS[p["authentication"]]
    return (f"LIVE • {p['environment'].upper()} • {p['id']}{certificate_notice(p)}\n"
            f"Server: {p['server']}\nDatabase: {p['database']}\n"
            f"{'whole buffer' if scope == 'buffer' else scope} • lines {first}–{end} • "
            f"{count} {'batch' if count == 1 else 'batches'}\n\n{login} sign-in • autocommit. "
            "Changes may persist after errors or cancellation.")
