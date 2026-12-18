from hashlib import sha256
import json
import os
import subprocess
from pathlib import Path
from uuid import uuid4

import sublime
import sublime_plugin

from .package.core.catalog import KINDS, PAGE_SIZE, catalog_request
from .package.core.controller import Controller
from .package.core.explorer import Tree, Node, left_layout, remove_left, object_sql, quote
from .package.core.library import REPORTS, TASKS, script
from .package.core.report_results import Report
from .package.core.results import error_location, heading
from .package.core.grid import Grid
from .package.core.settings import SETTINGS, migrate_settings
from .package.core.tsql import definition_text, confirmation_reason
from .package.core.profiles import (AUTH_LABELS, DRIVERS, change_profiles, choices, label,
                            target_name, validate_profile)
from .package.core.request import build_request, capture, preview

PANEL = "sql_server"
DETAILS = "sql_server_row"
TSQL = "Packages/SQL/TSQL.sublime-syntax"
STATE = "SublimeSqlServer.explorer-state.sublime-settings"
targets = {}
configured = {}
controllers = {}
errors = {}
browsers = {}
drafts = {}
editors = {}
reports = {}
grids = {}


def settings():
    return sublime.load_settings(SETTINGS)


def active(key):
    return key in controllers and controllers[key].active(key)


def current(window, target):
    key = window.id()
    try:
        return (window.is_valid() and target is not None and targets.get(key) is target
                and configured.get(key) in choices(settings()))
    except ValueError:
        return False


def default_syntax(view):
    if view.element() or view.settings().get("sql_server_explorer"):
        return
    syntax = view.syntax()
    if ((syntax and syntax.path == "Packages/SQL/SQL.sublime-syntax")
            or Path(view.file_name() or "").suffix.lower() in (".sql", ".tsql", ".ddl", ".dml")):
        view.assign_syntax(TSQL)


def plugin_loaded():
    try:
        migrate_settings(Path(sublime.packages_path()) / "User")
    except OSError:
        sublime.error_message("Could not migrate SQL Server settings. In Packages/User, rename "
                              "SublimeSqlServer.sublime-settings to SqlServerExplorer.sublime-settings "
                              "if the destination is absent, then restart Sublime Text.")

    # Sublime hot exit can restore a scratch view before the package loads.
    for window in sublime.windows():
        for view in window.views():
            default_syntax(view)
            if (view.settings().get("sql_server_explorer") and view.name() == "Object Explorer"
                    and not view.file_name() and view.is_scratch() and window.id() not in browsers):
                browsers[window.id()] = Browser(window, view)


def plugin_unloaded():
    for controller in controllers.values():
        controller.shutdown()
    for browser in list(browsers.values()):
        browser.close()
    for store in (controllers, targets, configured, errors, drafts, editors, browsers, reports, grids):
        store.clear()
    for window in sublime.windows():
        for view in window.views():
            view.erase_status(PANEL)


def update_status(view):
    window = view.window()
    if window and window.id() in targets:
        view.set_status(PANEL, "SQL Server • " + label(targets[window.id()]))
    else:
        view.erase_status(PANEL)


def select_target(window, profile, original=None):
    key = window.id()
    if active(key):
        sublime.status_message("Finish or cancel the current SQL request first.")
        return
    configured[key] = original or profile
    targets[key] = profile
    errors.pop(key, None)
    reports.pop(key, None)
    if key in browsers:
        browsers[key].reset()
    for view in window.views():
        update_status(view)


class SqlServerEvents(sublime_plugin.EventListener):
    def on_load(self, view):
        default_syntax(view)

    def on_query_context(self, view, key, operator, operand, match_all):
        if not key.startswith("sql_server_"):
            return None
        window = view.window()
        if not window:
            return False
        browser = browsers.get(window.id())
        tree = browser is not None and view == browser.view
        if key == "sql_server_grid":
            return view == window.find_output_panel(PANEL)
        if key == "sql_server_details":
            return view == window.find_output_panel(DETAILS)
        if key == "sql_server_tree":
            return tree
        if key.startswith("sql_server_bind_"):
            name = key.removeprefix("sql_server_")
            if not settings().get(name, False):
                return False
            if name == "bind_f5":
                return True
            return (tree or view in (window.find_output_panel(PANEL), window.find_output_panel(DETAILS))
                    or (not view.element() and view.match_selector(0, "source.sql")))

    def on_text_command(self, view, command_name, args):
        if (command_name == "drag_select" and args and args.get("by") == "words"
                and view.settings().get("sql_server_explorer") and "event" in args):
            return "sql_server_click", {"event": args["event"]}

    def on_activated(self, view):
        update_status(view)
        window = view.window()
        if window and not view.element() and not view.settings().get("sql_server_explorer"):
            editors[window.id()] = view

    def on_modified(self, view):
        if view.is_scratch() and draft_info(view):
            for other in view.buffer().views():
                other.set_scratch(False)

    def on_clone(self, view):
        if info := draft_info(view):
            view.settings().set("sql_server_origin", list(info))

    def on_pre_close(self, view):
        if view.buffer_id() in drafts and len(view.buffer().views()) == 1:
            drafts.pop(view.buffer_id(), None)

    def on_close(self, view):
        for key, browser in list(browsers.items()):
            if browser.view == view:
                browsers.pop(key)
                browser.dispose()
        for key, editor in list(editors.items()):
            if editor == view:
                editors.pop(key)

    def on_pre_close_window(self, window):
        key = window.id()
        for store in (targets, configured, errors, editors, browsers, reports, grids):
            store.pop(key, None)
        if controller := controllers.pop(key, None):
            controller.close(key)


class SqlServerSelectConnectionCommand(sublime_plugin.WindowCommand):
    def run(self, then=None):
        try:
            profiles = choices(settings())
        except ValueError as exc:
            sublime.error_message(str(exc))
            return

        def choose(index):
            if index == len(profiles):
                ConnectionManager(self.window, then).show()
                return
            if index >= 0 and self.window.is_valid():
                select_target(self.window, profiles[index])
                if then and targets.get(self.window.id()) is profiles[index]:
                    sublime.set_timeout(then)

        self.window.show_quick_panel([label(p) for p in profiles] + ["Manage Connections…"], choose)


class SqlServerManageConnectionsCommand(sublime_plugin.WindowCommand):
    def run(self):
        ConnectionManager(self.window).show()


class ConnectionManager:
    base_fields = {"id": "Connection name", "server": "Server or server\\instance",
              "database": "Database", "authentication": "Authentication",
              "environment": "Environment", "driver": "ODBC driver",
              "trust_server_certificate": "TLS certificate"}
    options = {"authentication": tuple(AUTH_LABELS),
               "driver": DRIVERS, "trust_server_certificate": (False, True)}
    captions = {"authentication": tuple(AUTH_LABELS.values()),
                "trust_server_certificate": ("Verify certificate", "Trust server certificate • skip verification")}

    def __init__(self, window, then=None):
        self.window = window
        self.then = then

    def menu(self, title, labels, callback, selected=0, cancel=None):
        def choose(index):
            def dispatch():
                if self.window.is_valid():
                    if index >= 0:
                        callback(index)
                    elif cancel:
                        cancel()
            sublime.set_timeout(dispatch)
        self.window.show_quick_panel(labels, choose, placeholder=title, selected_index=selected)

    def show(self):
        try:
            profiles = choices(dict(enable_live=True, profiles=settings().get("profiles", [])))
        except ValueError as exc:
            sublime.error_message(str(exc))
            return

        def choose(index):
            self.original = profiles[index - 1] if index else None
            self.draft = (self.original.copy() if index else
                          dict(id="", server="", database="", authentication="windows",
                               environment="dev", driver=DRIVERS[-1]))
            if index:
                self.form()
            else:
                self.edit(0)
        self.menu("Manage Connections", ["Add connection…"] + [label(p) for p in profiles], choose)

    @property
    def fields(self):
        if self.draft["authentication"] != "azure_mfa":
            return self.base_fields
        fields = self.base_fields.copy()
        del fields["trust_server_certificate"]
        optional = " (optional)" if self.draft["driver"] == DRIVERS[-1] else ""
        fields["username"] = "Entra sign-in name" + optional
        return fields

    def form(self, selected=0):
        labels = []
        for field, name in self.fields.items():
            value = self.draft.get(field, False)
            if field in self.captions:
                value = self.captions[field][self.options[field].index(value)]
            labels.append(f"{name}    {value or 'Enter a value…'}")
        enabled = settings().get("enable_live") is True
        actions = [("Save and select" if enabled else "Save, enable live connections and select", self.save)]
        if self.draft["authentication"] == "sql":
            actions.append(("Copy credential target and open Windows Credential Manager…", self.credentials))
        if self.original:
            actions.append(("Remove saved connection…", self.remove))

        def choose(index):
            if index < len(self.fields):
                self.edit(index)
            else:
                actions[index - len(self.fields)][1]()
        self.menu("Edit connection" if self.original else "Add connection",
                  labels + [name for name, _ in actions], choose, selected, self.show)

    def edit(self, index):
        field = list(self.fields)[index]
        value = self.draft.get(field, False if field in self.options else "")

        def accept(new):
            if field == "authentication":
                if new == "azure_mfa":
                    self.draft.pop("trust_server_certificate", None)
                else:
                    self.draft.pop("username", None)
            if field == "username" and not new:
                self.draft.pop(field, None)
            else:
                self.draft[field] = new
            sublime.set_timeout(lambda: self.form(index + 1))

        def cancel():
            sublime.set_timeout(lambda: self.form(index))

        if field in self.options:
            options = self.options[field]
            self.menu(self.fields[field], list(self.captions.get(field, options)),
                      lambda i: accept(options[i]), options.index(value), cancel)
        else:
            self.window.show_input_panel(self.fields[field], value, lambda s: accept(s.strip()), None, cancel)

    def credentials(self):
        try:
            profile = validate_profile(self.draft)
            sublime.set_clipboard(target_name(profile))
            control = Path(os.environ["SystemRoot"]) / "System32" / "control.exe"
            subprocess.Popen([str(control), "/name", "Microsoft.CredentialManager"],
                             creationflags=subprocess.CREATE_NO_WINDOW)
            sublime.message_dialog("Credential target copied. In Windows Credentials choose Add a generic "
                                   "credential and paste the target. Enter your SQL username and password there.")
        except (ValueError, OSError) as exc:
            sublime.error_message(str(exc))
        self.form()

    def remove(self):
        if sublime.ok_cancel_dialog("Remove this saved connection?\n\n" + label(self.original)
                                    + "\n\nWindows credentials will be kept.", "Remove"):
            self.commit(None)
        else:
            self.form()

    def save(self):
        try:
            profile = validate_profile(self.draft)
        except ValueError as exc:
            sublime.error_message(str(exc))
            self.form()
            return
        self.commit(profile)

    def commit(self, profile):
        config = settings()
        try:
            updated = change_profiles(config.get("profiles", []), self.original, profile)
        except ValueError as exc:
            sublime.error_message(str(exc))
            self.form()
            return
        affected = [w for w in sublime.windows() if self.original and configured.get(w.id()) == self.original]
        if any(active(w.id()) for w in affected + [self.window]):
            sublime.status_message("Finish or cancel the current SQL request first.")
            self.form()
            return
        if profile and config.get("enable_live") is not True:
            if not sublime.ok_cancel_dialog("Enable all saved live connections and select this profile?\n\n"
                                            + label(profile), "Enable and select"):
                self.form()
                return
            config.set("enable_live", True)
        config.set("profiles", updated)
        sublime.save_settings(SETTINGS)
        if profile != self.original:
            for window in affected:
                key = window.id()
                for store in (targets, configured, reports, errors):
                    store.pop(key, None)
                if browser := browsers.get(key):
                    browser.disconnect()
                for view in window.views():
                    update_status(view)
        if profile:
            select_target(self.window, profile)
            if self.then:
                sublime.set_timeout(self.then)
        else:
            self.show()


def require_target(window, callback):
    if current(window, targets.get(window.id())):
        callback()
    else:
        SqlServerSelectConnectionCommand(window).run(then=callback)


def regions(view):
    return [(r.a, r.b) for r in view.sel()]


def append(panel, text):
    panel.set_read_only(False)
    try:
        panel.run_command("append", {"characters": text})
    finally:
        panel.set_read_only(True)


def focus_editor(window, allow_empty=True):
    key = window.id()
    browser = browsers.get(key)
    tree_group = window.get_view_index(browser.view)[0] if browser and browser.view.is_valid() else -1
    view = editors.get(key)
    if (view and view.is_valid() and view.window() == window
            and not view.settings().get("sql_server_explorer")
            and window.get_view_index(view)[0] != tree_group):
        window.focus_view(view)
        return None
    groups = [i for i in range(window.num_groups()) if i != tree_group]
    for group in groups:
        if window.active_view_in_group(group):
            window.focus_group(group)
            return None
    if groups and window.active_group() != groups[0]:
        if not allow_empty:
            return groups[0]
        window.focus_group(groups[0])
    return None


def draft_info(view):
    info = drafts.get(view.buffer_id()) or view.settings().get("sql_server_origin")
    if isinstance(info, (tuple, list)) and len(info) == 3:
        return tuple(info)


def open_sql(window, target, name, text, category="script"):
    if not current(window, target):
        sublime.status_message("Target changed. Open the script again.")
        return
    # Give an empty editor group a real view before transferring focus.
    empty_group = focus_editor(window, allow_empty=False)
    view = window.new_file(syntax=TSQL)
    view.set_scratch(True)
    view.set_name(name)
    view.run_command("append", {"characters": text})
    view.sel().clear()
    view.sel().add(sublime.Region(0))
    if empty_group is not None:
        window.set_view_index(view, empty_group, 0)
        window.focus_view(view)
    info = (digest(target), category, name)
    drafts[view.buffer_id()] = info
    view.settings().set("sql_server_origin", list(info))
    editors[window.id()] = view
    update_status(view)


class SqlServerFocusResultsCommand(sublime_plugin.TextCommand):
    def run(self, edit):
        window = self.view.window()
        panel = window.find_output_panel(PANEL)
        if not panel:
            sublime.status_message("No SQL results yet.")
        elif self.view == panel:
            focus_editor(window)
        else:
            if not self.view.element() and not self.view.settings().get("sql_server_explorer"):
                editors[window.id()] = self.view
            window.run_command("show_panel", {"panel": "output." + PANEL})
            window.focus_view(panel)
            grid = grids.get(window.id())
            if grid and grid.first_row is not None and panel.sel() and panel.sel()[0].b == 0:
                point = panel.text_point(grid.first_row, 0)
                panel.sel().clear()
                panel.sel().add(sublime.Region(point))
                panel.show(point)


class SqlServerShowRowCommand(sublime_plugin.WindowCommand):
    def run(self):
        window = self.window
        grid = grids.get(window.id())
        panel = window.find_output_panel(PANEL)
        if not grid or not panel or not panel.sel():
            sublime.status_message("No SQL results yet.")
            return
        line = panel.rowcol(panel.sel()[0].b)[0]
        text = grid.details(grid.first_row if line == 0 else line)
        if not text:
            sublime.status_message("Place the caret on a result row.")
            return
        details = window.create_output_panel(DETAILS)
        details.settings().set("word_wrap", True)
        details.settings().set("wrap_width", 0)
        append(details, text)
        window.run_command("show_panel", {"panel": "output." + DETAILS})
        window.focus_view(details)
        details.set_viewport_position((0, 0), False)


def start_grid(window, header):
    if window.find_output_panel(DETAILS):
        window.destroy_output_panel(DETAILS)
    panel = window.create_output_panel(PANEL)
    panel.settings().set("word_wrap", False)
    panel.settings().set("highlight_line", True)
    grid = grids[window.id()] = Grid(header)
    append(panel, header)
    window.run_command("show_panel", {"panel": "output." + PANEL})
    return panel, grid


def show_report(window, header, report, done):
    panel, grid = start_grid(window, header)
    grid.feed(dict(type="columns", batch=1, set=1, names=report.names))
    append(panel, grid.feed(dict(type="rows", values=report.rows)) + grid.feed(done))


class SqlServerSortReportCommand(sublime_plugin.WindowCommand):
    def run(self):
        key = self.window.id()
        data = reports.get(key)
        if not data:
            sublime.status_message("Run an unedited report first.")
            return
        header, report, done = data
        options = [f"{name} • {order}" for name in report.names for order in ("ascending", "descending")]

        def choose(index):
            if index >= 0 and reports.get(key) is data:
                report.sort(index // 2, bool(index % 2))
                show_report(self.window, header, report, done)

        self.window.show_quick_panel(options, choose, placeholder="Sort displayed rows")


class SqlServerCopyReportCommand(sublime_plugin.WindowCommand):
    def run(self):
        data = reports.get(self.window.id())
        if not data:
            sublime.status_message("Run an unedited report first.")
            return
        sublime.set_clipboard(data[1].csv())
        sublime.status_message("Copied displayed report rows as CSV.")


class SqlServerRunCommand(sublime_plugin.WindowCommand):
    def run(self):
        window = self.window
        key = window.id()
        view = window.active_view()
        if not view or view.settings().get('sql_server_explorer'):
            return
        if key in controllers and controllers[key].active(key):
            sublime.status_message("A query is already running in this window.")
            return
        target = targets.get(key)
        draft = draft_info(view)
        if draft and draft[0] != digest(target):
            sublime.error_message("This tab was generated for another target. Reopen it from the current connection.")
            return
        revision = view.change_count()
        selection = regions(view)
        text = view.substr(sublime.Region(0, view.size()))
        try:
            if not current(window, target):
                raise ValueError("Choose SQL Server — Select Connection first.")
            request = build_request(uuid4().hex, target, text, selection)
            sql, first, scope = capture(text, selection)
        except ValueError as exc:
            sublime.error_message(str(exc))
            return

        is_report = (draft and draft[1] == "report" and scope == "buffer"
                     and text == REPORTS.get(draft[2]))
        reason = confirmation_reason(request["batches"])
        if reason:
            last = first + sql.removesuffix("\n").count("\n")
            prompt = reason + "\n\n" + preview(request, scope, (first, last))
            if sublime.yes_no_cancel_dialog(prompt, "Go Back", "Run SQL") != sublime.DIALOG_NO:
                return

        if (not window.is_valid() or not view.is_valid() or window.active_view() != view
                or not current(window, target)
                or view.change_count() != revision or regions(view) != selection
                or targets.get(key) is not target or target != request["profile"]
                or (key in controllers and controllers[key].active(key))):
            sublime.status_message("Run discarded. The source or target changed.")
            return

        controller = Controller(sublime.set_timeout)
        controllers[key] = controller
        errors.pop(key, None)
        reports.pop(key, None)
        header = heading(target) + (draft[2] + "\n" if is_report else "")
        panel, grid = start_grid(window, header)
        report = None

        def emit(event):
            nonlocal report
            if window.is_valid() and panel.is_valid() and controllers.get(key) is controller:
                if event["type"] == "error" and view.is_valid():
                    batch = event["batch"]
                    if 1 <= batch <= len(request["batches"]):
                        snapshot = dict(revision=revision, current_revision=view.change_count(),
                                        batches=request["batches"])
                        exact = error_location(snapshot, event)
                        line = exact or request["batches"][batch - 1]["line"]
                        event["source_line"] = line
                        if not exact:
                            event["text"] += " Location marks the batch start."
                        errors[key] = (view, revision, line)
                before = grid.displayed
                output = grid.feed(event)
                if output:
                    append(panel, output)
                if is_report:
                    if event["type"] == "columns":
                        report = Report(event["names"], [])
                    elif event["type"] == "rows" and report:
                        report.rows.extend(event["values"][:grid.displayed - before])
                    elif event["type"] == "done" and report and event["status"] == "ok":
                        reports[key] = (header, report, dict(event, truncated=grid.clipped or event["truncated"]))

        controller.start(key, request, emit)


class SqlServerCancelCommand(sublime_plugin.WindowCommand):
    def run(self):
        key = self.window.id()
        if controller := controllers.get(key):
            controller.cancel(key)


class SqlServerToggleResultsCommand(sublime_plugin.WindowCommand):
    def run(self):
        if self.window.active_panel() == "output." + PANEL:
            self.window.run_command("hide_panel")
        elif self.window.find_output_panel(PANEL):
            self.window.run_command("show_panel", {"panel": "output." + PANEL})
        else:
            sublime.status_message("No SQL results yet.")


class SqlServerGoToErrorCommand(sublime_plugin.WindowCommand):
    def run(self):
        location = errors.get(self.window.id())
        if not location:
            sublime.status_message("No SQL error location for this window.")
            return
        view, revision, line = location
        if not view.is_valid() or view.window() != self.window or view.change_count() != revision:
            sublime.status_message("The SQL source changed or closed. Run again to locate the error.")
            return
        point = view.text_point(line - 1, 0)
        self.window.focus_view(view)
        view.sel().clear()
        view.sel().add(sublime.Region(point))
        view.show_at_center(point)



def library(window, tasks):
    target = targets[window.id()]
    names = list(TASKS if tasks else REPORTS)

    def choose(index):
        if index < 0:
            return
        name = names[index]
        sql = script(name, target["database"])
        open_sql(window, target, name, sql, "task" if tasks else "report")

    window.show_quick_panel(names, choose, placeholder="Review a DBA draft" if tasks else "Open a report • F5 to run")


class SqlServerReportsCommand(sublime_plugin.WindowCommand):
    def run(self):
        require_target(self.window, lambda: library(self.window, False))


class SqlServerMaintenanceCommand(sublime_plugin.WindowCommand):
    def run(self):
        require_target(self.window, lambda: library(self.window, True))


def fetch_catalog(window, kind, callback, offset=0, oid=None, browser=None):
    key = window.id()
    target = targets.get(key)
    if active(key):
        sublime.status_message("Finish or cancel the current SQL request first.")
        return
    if not current(window, target):
        sublime.status_message("Select the connection again.")
        return
    try:
        options = settings().get("object_explorer", {})
        size = options.get("page_size", PAGE_SIZE) if isinstance(options, dict) else PAGE_SIZE
        request = catalog_request(uuid4().hex, target, kind, offset, oid, page_size=size)
    except ValueError as exc:
        sublime.error_message(str(exc))
        return
    if (not current(window, target) or active(key)
            or (browser and browsers.get(key) is not browser)):
        return
    rows = []
    diagnostics = []
    controller = Controller(sublime.set_timeout)
    controllers[key] = controller
    if browser:
        browser.pending = controller
        browser.view.set_status("catalog", "Loading…")

    def emit(event):
        if browser and browsers.get(key) is not browser:
            return
        if browser and event["type"] == "done":
            browser.pending = None
            browser.view.erase_status("catalog")
        if not current(window, target) or controllers.get(key) is not controller:
            return
        if event["type"] == "rows":
            rows.extend(event["values"])
        elif event["type"] == "error":
            diagnostics.append(event["text"])
        elif event["type"] == "done":
            if event["status"] == "ok":
                callback(rows, event["truncated"])
            elif event["status"] == "error" and diagnostics:
                sublime.error_message(diagnostics[0])
            else:
                sublime.status_message("Catalog request " + event["status"])

    controller.start(key, request, emit)


class SqlServerChangeDatabaseCommand(sublime_plugin.WindowCommand):
    def run(self):
        require_target(self.window, self.show)

    def show(self, offset=0):
        window = self.window
        target = targets[window.id()]

        def loaded(rows, more):
            names = [row[0] for row in rows]

            def choose(index):
                if index < 0 or not current(window, target):
                    return
                if index == len(names):
                    self.show(offset + len(rows))
                    return
                try:
                    changed = validate_profile(dict(target, database=names[index]))
                    if changed["database"] != names[index]:
                        raise ValueError("This database name cannot be represented safely.")
                    select_target(window, changed, configured[window.id()])
                except ValueError as exc:
                    sublime.error_message(str(exc))

            window.show_quick_panel(names + (["More databases…"] if more else []), choose)

        fetch_catalog(window, "databases", loaded, offset)


def digest(value):
    return sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


class Browser:
    """One read-only view per window, with no background polling."""
    def __init__(self, window, restored=None):
        self.window = window
        self.key = window.id()
        self.pending = None
        self.tree = Tree(KINDS, settings().get("object_explorer", {}))
        if restored:
            self.view = restored
            self.group = window.get_view_index(restored)[0]
            self.layout = window.layout()
            self.disconnect()
            return
        self.original = window.layout()
        original_view = window.active_view()
        if original_view:
            editors[self.key] = original_view
        window.set_layout(left_layout(self.original))
        self.layout = window.layout()
        self.group = window.num_groups() - 1
        window.focus_group(self.group)
        self.view = window.new_file()
        self.view.set_name("Object Explorer")
        self.view.set_scratch(True)
        self.view.set_read_only(True)
        for k, v in dict(sql_server_explorer=True, line_numbers=False, gutter=False, word_wrap=False,
                         draw_indent_guides=False, highlight_line=True, spell_check=False,
                         auto_complete=False, tab_size=2, translate_tabs_to_spaces=True,
                         scroll_past_end=False, line_padding_top=2, line_padding_bottom=2).items():
            self.view.settings().set(k, v)
        if original_view:
            editors[self.key] = original_view
        window.focus_view(self.view)
        self.reset()

    def disconnect(self):
        self.target = None
        self.tree.data.clear()
        self.nodes = [Node("connection", (), "Select connection…")]
        self.view.run_command("sql_server_draw", {"text": self.nodes[0].text})
        self.move(0)
        self.view.erase_status(PANEL)

    def reset(self):
        self.target = targets[self.key]
        self.offsets = {}
        self.tree.data.clear()
        self.tree.more.clear()
        self.tree.open.clear()
        self.tree.filter = ""
        self.saved = set(sublime.load_settings(STATE).get(digest(self.target), []))
        self.draw(3)

    def save(self, path):
        # Persist only opaque folder hashes. Reopening never triggers catalog reads.
        (self.saved.add if path in self.tree.open else self.saved.discard)(digest(path))
        sublime.load_settings(STATE).set(digest(self.target), sorted(self.saved)[:2000])
        sublime.save_settings(STATE)

    def restore(self):
        for _ in range(2):
            for node in self.tree.visible():
                if node.action in ("schema", "prefix") and digest(node.path) in self.saved:
                    self.tree.open.add(node.path)

    def close(self):
        if self.view.is_valid():
            self.view.close()
        if browsers.pop(self.key, None):
            self.dispose()

    def dispose(self):
        if self.pending:
            self.pending.close(self.key)
        # Sublime may still be removing sheets while on_close is running.
        sublime.set_timeout(self.restore_layout)

    def restore_layout(self):
        window = self.window
        if (window.is_valid() and self.key not in browsers
                and window.layout()["cells"] == self.layout["cells"]
                and not window.sheets_in_group(self.group)):
            layout = remove_left(window.layout(), self.group)
            if layout:
                window.set_layout(layout)

    def row(self):
        return self.view.rowcol(self.view.sel()[0].b)[0] if self.view.sel() else 0

    def move(self, row):
        point = self.view.text_point(max(0, min(row, len(self.nodes)-1)), 0)
        self.view.sel().clear()
        self.view.sel().add(sublime.Region(point))
        self.view.show(point)

    def draw(self, row=None):
        if row is None:
            row = self.row()
        db = self.target["database"]
        self.nodes = [Node("connection", (), label(self.target)),
                      Node("database", (), "Database  ·  " + db),
                      Node("filter", (), "Filter  ·  " + (self.tree.filter or "loaded objects"))]
        self.nodes.extend(self.tree.visible())
        self.nodes.extend([Node("reports", (), "Reports…"), Node("maintenance", (), "DBA tasks…"),
                           Node("manage_connections", (), "Manage Connections…")])
        self.view.run_command("sql_server_draw", {"text": "\n".join(n.text for n in self.nodes)})
        self.move(row)
        self.view.set_status("keys", "Enter open   / filter   G groups   R refresh   Esc editor")

    def load(self, kind, more=False):
        offset = self.offsets.get(kind, 0) if more else 0

        def loaded(rows, partial):
            self.offsets[kind] = offset + len(rows)
            self.tree.load(kind, rows, partial, append=more)
            self.tree.open.add((kind,))
            self.restore()
            self.draw()
            if not rows:
                sublime.status_message("No visible objects of this type.")

        fetch_catalog(self.window, kind, loaded, offset, browser=self)

    def object_menu(self, node):
        oid, schema, name = node.item
        target = self.target
        kind = node.path[0]
        qualified = f"{quote(schema)}.{quote(name)}"
        options = []
        if kind in ("tables", "views"):
            options.extend(["Select top 100", "Columns", "Keys and indexes", "Triggers"])
        if kind != "tables":
            options.append("Show definition")
        options.extend(["Dependencies", "Copy qualified name"])

        def choose(index):
            if index < 0 or not current(self.window, target) or browsers.get(self.key) is not self:
                return
            action = options[index]
            if action == "Copy qualified name":
                sublime.set_clipboard(qualified)
            elif action == "Show definition":
                def show(rows, more):
                    if not more:
                        open_sql(self.window, target, qualified, definition_text(kind, "".join(row[0] for row in rows)))
                fetch_catalog(self.window, kind, show, oid=oid, browser=self)
            else:
                open_sql(self.window, target, qualified, object_sql(action, schema, name))

        self.window.show_quick_panel(options, choose, placeholder=qualified)

    def filter(self):
        def apply(value):
            if self.view.is_valid() and browsers.get(self.key) is self:
                self.tree.filter = value.strip()
                self.draw(2)
                self.window.focus_view(self.view)
        self.window.show_input_panel("Filter loaded objects", self.tree.filter, apply, None, None)

    def act(self, action):
        if self.target is None and action != "editor":
            self.window.run_command("sql_server_select_connection")
            return
        row = min(self.row(), len(self.nodes)-1)
        node = self.nodes[row]
        path = node.path
        if action == "editor":
            focus_editor(self.window)
        elif action == "filter" or (action == "open" and node.action == "filter"):
            self.filter()
        elif action == "group":
            self.tree.grouped = not self.tree.grouped
            self.restore()
            self.draw()
        elif action == "refresh":
            if path:
                self.load(path[0])
            else:
                sublime.status_message("Select an object type to refresh.")
        elif action == "left" and (not node.expanded or self.tree.filter):
            if len(path) > 1:
                self.move(next(i for i, n in enumerate(self.nodes) if n.path == path[:-1]))
        elif action == "right" and node.expanded:
            if row+1 < len(self.nodes) and len(self.nodes[row+1].path) > len(path):
                self.move(row+1)
        elif node.action in ("schema", "prefix", "kind"):
            if path[0] not in self.tree.data:
                self.load(path[0])
            elif self.tree.filter:
                sublime.status_message("Clear the filter with / to collapse folders.")
            else:
                self.tree.open.symmetric_difference_update([path])
                if node.action != "kind":
                    self.save(path)
                if path in self.tree.open:
                    self.restore()
                self.draw()
        elif node.action == "more":
            self.load(path[0], True)
        elif node.action == "object":
            self.object_menu(node)
        elif node.action in ("reports", "maintenance", "connection", "database", "manage_connections"):
            command = {"connection": "select_connection", "database": "change_database"}.get(node.action, node.action)
            self.window.run_command("sql_server_" + command)


class SqlServerDrawCommand(sublime_plugin.TextCommand):
    def run(self, edit, text):
        if self.view.settings().get("sql_server_explorer"):
            self.view.set_read_only(False)
            try:
                self.view.replace(edit, sublime.Region(0, self.view.size()), text)
            finally:
                self.view.set_read_only(True)


class SqlServerClickCommand(sublime_plugin.TextCommand):
    def run(self, edit, event):
        browser = browsers.get(self.view.window().id())
        if browser and browser.view == self.view:
            point = self.view.window_to_text((event["x"], event["y"]))
            browser.move(self.view.rowcol(point)[0])
            sublime.set_timeout(lambda: browser.act("open") if self.view.is_valid() else None)


class SqlServerTreeCommand(sublime_plugin.WindowCommand):
    def run(self, action="open"):
        if browser := browsers.get(self.window.id()):
            browser.act(action)


class SqlServerObjectExplorerCommand(sublime_plugin.WindowCommand):
    def run(self):
        key = self.window.id()
        if browser := browsers.get(key):
            if browser.target is None:
                self.window.focus_view(browser.view)
                self.window.run_command("sql_server_select_connection")
            elif self.window.active_view() == browser.view:
                browser.close()
            else:
                self.window.focus_view(browser.view)
            return
        require_target(self.window, self.open)

    def open(self):
        try:
            if self.window.is_valid() and self.window.id() not in browsers:
                browsers[self.window.id()] = Browser(self.window)
        except ValueError as exc:
            sublime.error_message(str(exc))
