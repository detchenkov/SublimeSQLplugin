"""Verify the exact archive GitHub will distribute, including the native driver import."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def verify(filename):
    listing = json.loads((ROOT / "docs/package-control.json").read_text())
    prefix = listing["name"] + "/"
    required = {".python-version", ".no-sublime-package", "Default.sublime-commands",
                "Default (Windows).sublime-keymap", "Main.sublime-menu", "SublimeSqlServer.py",
                "SqlServerExplorer.sublime-settings", "README.md", "GUIDE.md",
                "messages.json", "messages/install.txt", "CHANGELOG.md", "package/vendor/LICENSE.txt", "package/vendor/pyodbc.cp314-win_amd64.pyd",
                "LICENSE", "THIRD_PARTY_NOTICES.md"}
    required.update(p.relative_to(ROOT).as_posix() for p in (ROOT / "package").rglob("*.py"))
    with zipfile.ZipFile(filename) as archive, tempfile.TemporaryDirectory() as temp:
        files = {f.filename for f in archive.infolist() if not f.is_dir()}
        expected = {prefix + name for name in required}
        if files != expected:
            raise ValueError(f"Unexpected archive manifest: {files ^ expected}")
        archive.extractall(temp)
        folder = Path(temp) / listing["name"]
        config = json.loads((folder / "SqlServerExplorer.sublime-settings").read_text())
        if config["enable_live"] or config["profiles"] or "helper_python" in config:
            raise ValueError("Unsafe release settings")
        # A fresh interpreter releases the Windows DLL handles before temp cleanup.
        probe = """
import sys
sys.path.insert(0, sys.argv[1])
from package.vendor import pyodbc
from package.core.controller import Controller
assert pyodbc.version == "5.5.0"
assert isinstance(pyodbc.drivers(), list)
import ctypes
from pathlib import Path
kernel = ctypes.WinDLL("kernel32", use_last_error=True)
kernel.GetModuleHandleW.restype = ctypes.c_void_p
handle = kernel.GetModuleHandleW("msvcp140.dll")
assert handle, "System runtime was not loaded"
path = ctypes.create_unicode_buffer(32768)
assert kernel.GetModuleFileNameW(ctypes.c_void_p(handle), path, len(path))
system = ctypes.create_unicode_buffer(32768)
assert kernel.GetSystemDirectoryW(system, len(system))
assert Path(path.value).samefile(Path(system.value) / "msvcp140.dll"), path.value
print("Loaded runtime:", path.value)
"""
        subprocess.run([sys.executable, "-I", "-B", "-S", "-c", probe, str(folder)],
                       check=True, timeout=10, cwd=temp)
        print(f"Verified {len(files)} release files and bundled pyodbc")


if __name__ == "__main__":
    verify(sys.argv[1])
