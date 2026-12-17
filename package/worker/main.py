"""Validate and run one request on a background thread."""
from ..core.catalog import valid_catalog
from ..core.profiles import validate_profile
from ..core.protocol import integer
from ..core.request import request_limits
from .catalog import catalog
from .odbc_runner import connect, execute


def valid(request):
    limits = request.get("limits")
    batches = request.get("batches")
    try:
        caps = request_limits(validate_profile(request.get("profile")))
    except ValueError:
        return False
    if not (type(request.get("v")) is int and request["v"] == 1
            and isinstance(limits, dict) and limits.keys() == caps.keys()
            and all(integer(limits[k]) and limits[k] <= cap for k, cap in caps.items())):
        return False
    if request.get("op") == "catalog":
        return valid_catalog(request)
    return (request.get("op") == "execute"
            and isinstance(batches, list) and batches
            and all(isinstance(b, dict) and integer(b.get("line"))
                    and isinstance(b.get("sql"), str) and b["sql"].strip() for b in batches))


def run(request, emit, cancel):
    if not valid(request):
        emit("error", batch=1, sqlstate="", text="Invalid v1 request, target or limits.")
        return "error", 0, False
    cancel.check()
    operation = catalog if request["op"] == "catalog" else execute
    return operation(request, connect, emit, cancel)
