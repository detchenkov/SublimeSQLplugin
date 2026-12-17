import ast
import json
from pathlib import Path
import unittest

PACKAGE = Path(__file__).resolve().parents[1]


class PackageTests(unittest.TestCase):
    def test_unpacked_release_and_preferences(self):
        self.assertTrue((PACKAGE / ".no-sublime-package").is_file())
        self.assertTrue((PACKAGE / "package/worker/main.py").is_file())
        palette = json.loads((PACKAGE / "Default.sublime-commands").read_text(encoding="utf8"))
        menu = json.loads((PACKAGE / "Main.sublime-menu").read_text(encoding="utf8"))
        entries = [item for item in palette if item["command"] == "edit_settings"]
        self.assertEqual(len(entries), 2)
        for item in entries:
            path = item["args"]["base_file"]
            self.assertIn(path, json.dumps(menu))
            self.assertTrue(path.startswith("${packages}/SqlServerExplorer/"))
            self.assertTrue((PACKAGE / path.split("/")[-1]).is_file())

    def test_system_runtime(self):
        vendor = PACKAGE / "package/vendor"
        self.assertEqual(list(vendor.glob("*.dll")), [])
        extension = (vendor / "pyodbc.cp314-win_amd64.pyd").read_bytes().lower()
        self.assertFalse(b"msvcp140-" in extension, "Private runtime dependency")
        self.assertTrue(b"msvcp140.dll\0" in extension)

    def test_commands(self):
        palette = json.loads((PACKAGE / "Default.sublime-commands").read_text(encoding="utf8"))
        commands = {entry["command"] for entry in palette}
        source = (PACKAGE / "SublimeSqlServer.py").read_text(encoding="utf8")
        classes = {node.name for node in ast.parse(source).body if isinstance(node, ast.ClassDef)}
        for name in ("select_connection", "manage_connections", "run", "cancel", "toggle_results", "go_to_error",
                     "focus_results", "show_row", "object_explorer", "reports", "maintenance", "change_database"):
            self.assertIn("sql_server_" + name, commands)
            self.assertIn("SqlServer" + name.title().replace("_", "") + "Command", classes)

    def test_defaults(self):
        self.assertEqual((PACKAGE / ".python-version").read_text().strip(), "3.14")
        settings = json.loads((PACKAGE / "SublimeSqlServer.sublime-settings").read_text())
        self.assertEqual(settings["profiles"], [])
        self.assertFalse(settings["enable_live"])
        self.assertFalse(any(value for key, value in settings.items() if key.startswith("bind_")))
        self.assertEqual(settings["object_explorer"]["page_size"], 1000)
        self.assertNotIn("helper_python", settings)

    def test_keys(self):
        keys = json.loads((PACKAGE / "Default (Windows).sublime-keymap").read_text())
        bindings = {tuple(k["keys"]): k for k in keys}
        self.assertEqual(bindings[("f6",)]["command"], "sql_server_focus_results")
        self.assertEqual(bindings[("shift+f5",)]["command"], "sql_server_cancel")
        self.assertEqual(bindings[("ctrl+shift+f5",)]["command"], "sql_server_reports")
        for k in keys:
            self.assertTrue(k.get("context"))
            if k["command"] == "sql_server_tree":
                self.assertEqual(k["context"][0]["key"], "sql_server_tree")
        for name in ("ctrl+r", "f8"):
            self.assertFalse(json.loads((PACKAGE / "SublimeSqlServer.sublime-settings").read_text())
                             ["bind_" + name.replace("+", "_")])
        self.assertEqual(keys[0]["command"], "sql_server_run")
        contexts = {c["key"]: c["operand"] for c in keys[0]["context"]}
        self.assertEqual(contexts, {"selector": "source.sql", "sql_server_bind_f5": True})
