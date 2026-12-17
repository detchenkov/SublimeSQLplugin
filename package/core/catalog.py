"""Object Explorer request contract shared by the editor and database thread."""
from .profiles import validate_profile
from .protocol import integer
from .request import request_limits


KINDS = {"tables": "Tables", "views": "Views", "procedures": "Stored Procedures",
         "functions": "Functions", "triggers": "Triggers"}
PAGE_SIZE = 1000
MAX_PAGE_SIZE = 5000


def valid_catalog(request):
    kind = request.get("kind")
    offset = request.get("offset")
    oid = request.get("object_id")
    size = request.get("page_size", PAGE_SIZE)
    return (request.keys() <= {"v", "id", "op", "profile", "limits", "kind", "offset",
                               "object_id", "page_size"}
            and integer(size) and size <= MAX_PAGE_SIZE
            and isinstance(kind, str) and (kind in KINDS or kind == "databases")
            and integer(offset, 0) and offset <= 2147483647
            and (oid is None or (integer(oid) and oid <= 2147483647 and offset == 0
                                 and kind not in ("databases", "tables"))))


def catalog_request(run_id, profile, kind, offset=0, object_id=None, page_size=PAGE_SIZE):
    if isinstance(object_id, str) and object_id.isascii() and object_id.isdecimal():
        object_id = int(object_id)
    profile = validate_profile(profile)
    request = dict(v=1, id=run_id, op="catalog", profile=profile,
                   kind=kind, offset=offset, object_id=object_id, page_size=page_size,
                   limits=request_limits(profile))
    if not valid_catalog(request):
        raise ValueError("Invalid catalog category, offset, object ID or page size.")
    return request
