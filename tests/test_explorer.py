import unittest

from package.core.explorer import Tree, prefix, quote, left_layout, object_sql


KINDS = {"procedures": "Stored Procedures", "tables": "Tables"}
ROWS = [["42", "dbo", "p_sys_proc"], ["41", "mig", "p_pro_new"],
        ["5", "dbo", "p_pro_customer_insert"], ["6", "dbo", "p_pro_customer_update"],
        ["7", "dbo", "GetUsers"], ["9", "dbo", "usp_data_a"]]


class TreeTests(unittest.TestCase):
    def setUp(self):
        self.tree = Tree(KINDS, {})
        self.tree.load("procedures", ROWS, False)
        self.tree.open.update({("procedures",), ("procedures", "dbo"),
                               ("procedures", "dbo", "p_pro")})

    def test_one_level(self):
        rows = self.tree.visible()
        self.assertEqual([r.title for r in rows if r.action == "schema"], ["dbo", "mig"])
        self.assertEqual([r.title for r in rows if r.action == "prefix"],
                         ["p_pro", "p_sys", "usp_data", "Ungrouped"])
        self.assertEqual([r.title for r in rows if r.action == "object"],
                         ["p_pro_customer_insert", "p_pro_customer_update"])
        self.assertEqual(rows[0].count, 6)
        self.assertEqual(rows[1].count, 5)
        self.assertIn("p_pro  (2)", next(r.text for r in rows if r.title == "p_pro"))

    def test_rules(self):
        for name in ("p_pro", "plain", "p__x", "_x_y", "a_b_"):
            self.assertIsNone(prefix(name, {}))
        self.assertEqual(prefix("abc-def-rest", {"separator": "-"}), "abc-def")
        self.assertEqual(prefix("t_log", {"depth": 1}), "t")
        self.assertEqual(prefix("abc_01_data", {"pattern": r"^(\w+?)_\d+_"}), "abc")
        self.assertIsNone(prefix("abc", {"pattern": "^xyz"}))
        for bad in ({"pattern": "["}, {"separator": ""}, {"depth": -1}):
            with self.assertRaises(ValueError):
                prefix("x_y_z", bad)

    def test_config_and_flat_mode(self):
        tree = Tree(KINDS, {"grouping": {"tables": {"depth": 1}}})
        tree.load("tables", [["1", "dbo", "t_group_a"]], False)
        tree.open.update({("tables",), ("tables", "dbo")})
        self.assertTrue(any(r.title == "t" for r in tree.visible()))
        tree.grouped = False
        self.assertTrue(any(r.title == "t_group_a" for r in tree.visible()))

    def test_filter_and_paging(self):
        self.tree.load("procedures", [["10", "mig", "p_sys_unique"]], True, append=True)
        self.assertTrue(any(r.action == "more" for r in self.tree.visible()))
        self.tree.filter = "UNIQUE"
        self.assertEqual([r.title for r in self.tree.visible() if r.action == "object"], ["p_sys_unique"])
        self.tree.filter = ""
        self.assertEqual(len(self.tree.data["procedures"]), 7)
        self.tree.load("procedures", [], False)
        self.assertFalse(any(r.action in ("object", "more") for r in self.tree.visible()))

    def test_safe_sql(self):
        self.assertEqual(quote("a]b"), "[a]]b]")
        sql = object_sql("Select top 100", "my]schema", "weird];--")
        self.assertIn("[my]]schema].[weird]];--]", sql)
        sql = object_sql("Dependencies", "dbo", "O'Brien")
        self.assertIn("O''Brien", sql)

    def test_layout(self):
        old = dict(cols=[0, .5, 1], rows=[0, 1], cells=[[0,0,1,1], [1,0,2,1]])
        new = left_layout(old)
        self.assertEqual(new["cells"], [[1,0,2,1], [2,0,3,1], [0,0,1,1]])
        self.assertEqual(old["cols"], [0,.5,1])
        self.assertEqual(new["cols"][-1], 1)

    def test_hot_exit_layout(self):
        from package.core.explorer import remove_left
        layout = dict(cols=[0, .5, 1], rows=[0, 1], cells=[[0,0,1,1], [1,0,2,1]])
        self.assertEqual(remove_left(left_layout(layout), 2), layout)
        self.assertIsNone(remove_left(layout, 0))
        self.assertIsNone(remove_left(layout, 1))
