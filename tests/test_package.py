import ast
import json
from pathlib import Path
import unittest
from tempfile import TemporaryDirectory

PACKAGE = Path(__file__).resolve().parents[1]


class PackageTests(unittest.TestCase):
    def test_open_definition_with_empty_editor_group(self):
        from unittest.mock import Mock
        tree = ast.parse((PACKAGE / "SublimeSqlServer.py").read_text(encoding="utf8"))
        tree.body = [node for node in tree.body if isinstance(node, ast.FunctionDef)
                     and node.name in ("open_sql", "focus_editor")]
        window = Mock()
        window.active_group.return_value = 1
        window.active_view_in_group.return_value = None
        sibling = Mock()
        sibling.window.return_value = window
        sibling.settings.return_value.get.return_value = False
        window.get_view_index.return_value = (1, 0)
        window.num_groups.return_value = 2
        env = dict(current=lambda *args: True, editors={window.id(): sibling},
                   browsers={window.id(): Mock(group=1)}, drafts={}, digest=str,
                   sublime=Mock(), TSQL="TSQL", update_status=Mock())
        exec(compile(tree, "SublimeSqlServer.py", "exec"), env)
        sql = "CREATE FUNCTION dbo.f() RETURNS int AS BEGIN RETURN 1 END"
        env["open_sql"](window, {}, "dbo.f", sql)
        view = window.new_file.return_value
        window.focus_group.assert_not_called()
        window.set_view_index.assert_called_once_with(view, 0, 0)
        window.focus_view.assert_called_once_with(view)
        view.run_command.assert_called_once_with("append", {"characters": sql})
        view.show.assert_not_called()

    def test_ui_text_encoding(self):
        source = (PACKAGE / "SublimeSqlServer.py").read_text(encoding="utf8")
        self.assertIn("Select connection\u2026", source)
        self.assertNotIn("\u00e2\u20ac", source)

    def test_close_unrelated_tab_does_not_inspect_buffer(self):
        from unittest.mock import Mock
        tree = ast.parse((PACKAGE / "SublimeSqlServer.py").read_text(encoding="utf8"))
        events = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "SqlServerEvents")
        tree.body = [n for n in events.body if n.name == "on_pre_close"]
        env = dict(drafts={})
        exec(compile(tree, "SublimeSqlServer.py", "exec"), env)
        view = Mock()
        env["on_pre_close"](None, view)
        view.buffer.assert_not_called()

    def test_deferred_tree_close_preserves_neighboring_sheets(self):
        from unittest.mock import Mock
        tree = ast.parse((PACKAGE / "SublimeSqlServer.py").read_text(encoding="utf8"))
        browser = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Browser")
        browser.body = [n for n in browser.body if getattr(n, "name", "") in ("dispose", "restore_layout")]
        tree.body = [browser]
        env = dict(sublime=Mock(), browsers={}, remove_left=Mock())
        exec(compile(tree, "SublimeSqlServer.py", "exec"), env)
        instance = env["Browser"]()
        instance.pending, instance.key, instance.group = None, 1, 1
        instance.window = window = Mock()
        instance.layout = window.layout.return_value = {"cells": [[1, 0, 2, 1], [0, 0, 1, 1]]}
        instance.dispose()
        window.layout.assert_not_called()
        callback, = env["sublime"].set_timeout.call_args.args
        window.sheets_in_group.return_value = [Mock()]
        callback()
        window.set_layout.assert_not_called()
        window.sheets_in_group.return_value = []
        callback()
        window.set_layout.assert_called_once_with(env["remove_left"].return_value)

    def test_unpacked_release_and_preferences(self):
        self.assertTrue((PACKAGE / ".no-sublime-package").is_file())
        self.assertTrue((PACKAGE / "package/worker/main.py").is_file())
        palette = json.loads((PACKAGE / "Default.sublime-commands").read_text(encoding="utf8"))
        menu = json.loads((PACKAGE / "Main.sublime-menu").read_text(encoding="utf8"))
        entries = [item for item in palette if item["command"] == "edit_settings"]
        self.assertEqual(len(entries), 2)
        self.assertIn('"caption": "SqlServerExplorer"', json.dumps(menu))
        self.assertEqual({i["args"]["base_file"] for i in entries}, {
            "${packages}/SqlServerExplorer/SqlServerExplorer.sublime-settings",
            "${packages}/SqlServerExplorer/Default (${platform}).sublime-keymap",
        })
        for item in entries:
            self.assertTrue(item["caption"].startswith("Preferences: SqlServerExplorer"))
            path = item["args"]["base_file"]
            self.assertIn(path, json.dumps(menu))
            self.assertTrue(path.startswith("${packages}/SqlServerExplorer/"))
            self.assertTrue((PACKAGE / path.split("/")[-1].replace("${platform}", "Windows")).is_file())

    def test_legacy_user_settings(self):
        from package.core.settings import migrate_settings, SETTINGS
        with TemporaryDirectory() as root:
            user = Path(root)
            old = user / "SublimeSqlServer.sublime-settings"
            new = user / "SqlServerExplorer.sublime-settings"
            self.assertEqual(SETTINGS, new.name)
            migrate_settings(user)
            self.assertFalse(new.exists())
            old.write_bytes(b'// preferences\n{"bind_f5": true}')
            migrate_settings(user)
            self.assertFalse(old.exists())
            self.assertEqual(new.read_bytes(), b'// preferences\n{"bind_f5": true}')
            old.write_bytes(b'{"bind_f5": false}')
            new.write_bytes(b"{}")
            migrate_settings(user)
            self.assertEqual(new.read_bytes(), b"{}")

    def test_credential_manager_has_no_console(self):
        tree = ast.parse((PACKAGE / "SublimeSqlServer.py").read_text(encoding="utf8"))
        calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
                 and ast.unparse(node.func) == "subprocess.Popen"]
        self.assertEqual(len(calls), 1)
        self.assertIn(("creationflags", "subprocess.CREATE_NO_WINDOW"),
                      [(kw.arg, ast.unparse(kw.value)) for kw in calls[0].keywords])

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
        settings = json.loads((PACKAGE / "SqlServerExplorer.sublime-settings").read_text())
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
            self.assertFalse(json.loads((PACKAGE / "SqlServerExplorer.sublime-settings").read_text())
                             ["bind_" + name.replace("+", "_")])
        self.assertEqual(keys[0]["command"], "sql_server_run")
        contexts = {c["key"]: c["operand"] for c in keys[0]["context"]}
        self.assertEqual(contexts, {"selector": "source.sql", "sql_server_bind_f5": True})
