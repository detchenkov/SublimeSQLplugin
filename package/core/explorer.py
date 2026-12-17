"""Path tuples identify folders independently of labels and row positions."""
from collections import defaultdict
from dataclasses import dataclass
import re


def prefix(name, rule):
    if not isinstance(rule, dict):
        raise ValueError("Each grouping rule must be an object.")
    if "pattern" in rule:
        try:
            match = re.match(rule["pattern"], name)
        except (TypeError, re.error, OverflowError) as exc:
            raise ValueError("Invalid explorer prefix pattern.") from exc
        return (match.group(1 if match.re.groups else 0) or None) if match else None
    depth, separator = rule.get("depth", 2), rule.get("separator", "_")
    if type(depth) is not int or not 1 <= depth <= 128 or not isinstance(separator, str) or not separator:
        raise ValueError("Choose a nonempty separator and a depth from 1 to 128.")
    parts = name.split(separator, depth)
    if len(parts) == depth + 1 and all(parts):
        return separator.join(parts[:-1])
    return None


@dataclass(frozen=True)
class Node:
    action: str
    path: tuple
    title: str
    count: int | None = None
    expanded: bool = False
    item: tuple | None = None
    partial: bool = False

    @property
    def text(self):
        folder = self.action in ("kind", "schema", "prefix")
        marker = ("▾ " if self.expanded else "▸ ") if folder else "  "
        count = "" if self.count is None else f"  ({self.count}{'+' if self.partial else ''})"
        title = self.title.replace("\n", "↵").replace("\r", "↵").replace("\t", "⇥")
        return "  " * (len(self.path) - 1) + marker + title + count


class Tree:
    def __init__(self, kinds, config):
        if not isinstance(config, dict) or not isinstance(config.get("grouping", {}), dict):
            raise ValueError("Check object_explorer and grouping settings.")
        self.kinds = kinds
        self.rules = config.get("grouping", {})
        for rule in self.rules.values():
            prefix("test", rule)
        self.grouped = config.get("group_by_prefix", True)
        self.schemas = config.get("group_by_schema", True)
        self.open = set()
        self.data = {}
        self.more = set()
        self.filter = ""

    def load(self, kind, rows, more, append=False):
        items = self.data.setdefault(kind, {}) if append else {}
        for object_id, schema, name in rows:
            items[object_id] = (object_id, schema, name)
        self.data[kind] = items
        (self.more.add if more else self.more.discard)(kind)

    def visible(self):
        nodes = []
        needle = self.filter.casefold()

        def folder(action, path, title, size):
            expanded = path in self.open or bool(needle)
            nodes.append(Node(action, path, title, size, expanded, partial=path[0] in self.more))
            return expanded

        def leaves(path, items):
            for item in items:
                object_id, schema, name = item
                title = name if self.schemas else f"{schema}.{name}"
                nodes.append(Node("object", path + (object_id,), title, item=item))

        for kind, title in self.kinds.items():
            rows = self.data.get(kind)
            if rows is None:
                nodes.append(Node("kind", (kind,), title))
                continue
            matches = sorted((row for row in rows.values()
                              if needle in f"{row[1]}.{row[2]}".casefold()),
                             key=lambda row: (row[1].casefold(), row[2].casefold(), row[2]))
            if not folder("kind", (kind,), title, len(matches)):
                continue
            schemas = defaultdict(list)
            for item in matches:
                schemas[item[1] if self.schemas else None].append(item)
            for schema, items in schemas.items():
                path = (kind,)
                if self.schemas:
                    path += (schema,)
                    if not folder("schema", path, schema, len(items)):
                        continue
                if not self.grouped:
                    leaves(path, items)
                    continue
                groups = defaultdict(list)
                for item in items:
                    groups[prefix(item[2], self.rules.get(kind, {}))].append(item)
                for group in sorted(groups, key=lambda g: (g is None, (g or "").casefold())):
                    group_path = path + (group,)
                    if folder("prefix", group_path, group or "Ungrouped", len(groups[group])):
                        leaves(group_path, groups[group])
            if kind in self.more:
                nodes.append(Node("more", (kind, -1), "Load more…"))
        return nodes


def left_layout(layout):
    """Keep the original group indexes by appending the new left-hand cell."""
    return dict(cols=[0.0] + [.28 + .72*x for x in layout["cols"]], rows=layout["rows"][:],
                cells=[[a+1, b, c+1, d] for a, b, c, d in layout["cells"]]
                      + [[0, 0, 1, len(layout["rows"])-1]])


def remove_left(layout, group):
    """Reverse only the explorer's own layout, retaining resized editor columns."""
    cells, cols, rows = layout["cells"], layout["cols"], layout["rows"]
    if (len(cols) < 3 or group != len(cells)-1 or cells[-1] != [0, 0, 1, len(rows)-1]
            or any(a == 0 for a, b, c, d in cells[:-1])):
        return None
    return dict(cols=[round((x-cols[1])/(1-cols[1]), 10) for x in cols[1:]], rows=rows[:],
                cells=[[a-1, b, c-1, d] for a, b, c, d in cells[:-1]])


def quote(name):
    return "[" + name.replace("]", "]]") + "]"


def object_sql(action, schema, name):
    qualified = f"{quote(schema)}.{quote(name)}"
    oid = "OBJECT_ID(N'" + qualified.replace("'", "''") + "')"
    if action == "Select top 100":
        return f"SELECT TOP (100) *\nFROM {qualified};"
    if action == "Dependencies":
        return ("SELECT OBJECT_SCHEMA_NAME(referencing_id) AS source_schema,\n"
                "       OBJECT_NAME(referencing_id) AS source_object,\n"
                "       referenced_schema_name, referenced_entity_name\n"
                "FROM sys.sql_expression_dependencies\n"
                f"WHERE referencing_id = {oid} OR referenced_id = {oid};")
    if action == "Columns":
        return ("SELECT column_id, name, TYPE_NAME(user_type_id) AS data_type,\n"
                "       max_length, precision, scale, is_nullable, is_identity\n"
                f"FROM sys.columns WHERE object_id = {oid} ORDER BY column_id;")
    if action == "Keys and indexes":
        return ("SELECT i.name, i.type_desc, i.is_primary_key, i.is_unique,\n"
                "       c.name AS column_name, ic.key_ordinal, ic.is_included_column\n"
                "FROM sys.indexes AS i JOIN sys.index_columns AS ic\n"
                "  ON i.object_id = ic.object_id AND i.index_id = ic.index_id\n"
                "JOIN sys.columns AS c ON c.object_id = ic.object_id AND c.column_id = ic.column_id\n"
                f"WHERE i.object_id = {oid} ORDER BY i.index_id, ic.index_column_id;")
    if action == "Triggers":
        return f"SELECT name, is_disabled FROM sys.triggers WHERE parent_id = {oid};"
    raise ValueError("Unsupported object action.")
