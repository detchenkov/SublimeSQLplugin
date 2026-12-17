import csv
from io import StringIO
import unittest

from package.core.report_results import Report


class ReportTests(unittest.TestCase):
    def test_numeric_and_null(self):
        rows = [["10"], [None], ["2"]]
        report = Report(["n"], rows)
        report.sort(0, False)
        self.assertEqual(report.rows, [["2"], ["10"], [None]])
        report.sort(0, True)
        self.assertEqual(report.rows, [["10"], ["2"], [None]])
        self.assertEqual(rows[1], [None])

    def test_csv_quotes_and_protects_formulas(self):
        report = Report(["n", "n"], [["x,y", "\t=1"], ["a\nb", "+42"], [None, "NULL"]])
        data = list(csv.reader(StringIO(report.csv())))
        self.assertEqual(data, [["n", "n"], ["x,y", "'\t=1"], ["a\nb", "'+42"], ["NULL", '"NULL"']])

    def test_no_mixed_type_error(self):
        report = Report(["job"], [["job B"], ["12"], ["Job A"]])
        report.sort(0, False)
        self.assertEqual(report.rows[-1], ["job B"])
