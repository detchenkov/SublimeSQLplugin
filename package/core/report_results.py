"""Sort or copy displayed rows from the last single-result report."""
import csv
from decimal import Decimal, InvalidOperation
from io import StringIO


def sort_value(text):
    try:
        number = Decimal(text)
        if number.is_finite():
            return (0, number)
    except InvalidOperation:
        pass
    return (1, text.casefold())


def spreadsheet_value(value):
    if value is None:
        return "NULL"
    if value == "NULL":
        return '"NULL"'
    if value.startswith(("\t", "\r", "\n")) or value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


class Report:
    def __init__(self, names, rows):
        self.names = names
        self.rows = list(rows)

    def sort(self, column, descending):
        known = [row for row in self.rows if row[column] is not None]
        known.sort(key=lambda row: sort_value(row[column]), reverse=descending)
        self.rows = known + [row for row in self.rows if row[column] is None]

    def csv(self):
        output = StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(map(spreadsheet_value, self.names))
        for row in self.rows:
            writer.writerow(map(spreadsheet_value, row))
        return output.getvalue()
