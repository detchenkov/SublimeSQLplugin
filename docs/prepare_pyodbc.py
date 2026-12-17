"""Prepare the pinned Windows wheel without redistributing its private runtime."""
from hashlib import sha256
from pathlib import Path
import sys
from zipfile import ZipFile

VENDOR = Path(__file__).resolve().parents[1] / "package/vendor"
WHEEL_SHA256 = "cea9085022ba27e12f8f45a4449353f1f3a6f888a99397d22f2497b701060a4d"
EXTENSION = "pyodbc.cp314-win_amd64.pyd"


def prepare(wheel):
    if sha256(wheel.read_bytes()).hexdigest() != WHEEL_SHA256:
        raise ValueError("Expected the pyodbc 5.5.0 CPython 3.14 Windows x64 wheel")
    with ZipFile(wheel) as archive:
        data = archive.read(EXTENSION)
        license_text = archive.read("pyodbc-5.5.0.dist-info/licenses/LICENSE.txt")
    # Restore the original import name, preserving all PE offsets.
    private = b"msvcp140-a4c2229bdc2a2a630acdc095b4d86008.dll\0"
    if data.count(private) != 1:
        raise ValueError("Unexpected pyodbc import table")
    standard = b"msvcp140.dll".ljust(len(private), b"\0")
    (VENDOR / EXTENSION).write_bytes(data.replace(private, standard))
    (VENDOR / "LICENSE.txt").write_bytes(license_text)


if __name__ == "__main__":
    prepare(Path(sys.argv[1]))
