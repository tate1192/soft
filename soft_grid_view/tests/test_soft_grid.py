# Copyright 2026 Softteknik Bilisim
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html).

from datetime import date, timedelta

from odoo.exceptions import UserError, ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.tools import get_lang


@tagged("post_install", "-at_install")
class TestSoftGrid(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.demo = cls.env["soft.grid.demo"]
        cls.alice = cls.env["res.partner"].create({"name": "Alice Grid"})
        cls.bob = cls.env["res.partner"].create({"name": "Bob Grid"})
        # Week of Monday 2026-03-02.
        cls.line_alice_monday = cls._line(cls.alice, "2026-03-02", 2.0, planned=8.0)
        cls.line_alice_wednesday = cls._line(cls.alice, "2026-03-04", 1.0, planned=4.0)
        cls.line_bob_wednesday = cls._line(cls.bob, "2026-03-04", 3.0)
        # Outside of the tested week.
        cls.line_bob_next_week = cls._line(cls.bob, "2026-03-10", 5.0)

    @classmethod
    def _line(cls, partner, day, hours, planned=0.0, category="development"):
        return cls.demo.create(
            {
                "name": "Line",
                "partner_id": partner.id,
                "date": date.fromisoformat(day),
                "hours": hours,
                "planned_hours": planned,
                "category": category,
            },
        )

    def _read(self, **kwargs):
        """Call the grid read, optionally in another language."""
        lang = kwargs.pop("lang", None)
        values = {
            "domain": [],
            "row_fields": ["partner_id"],
            "col_field": "date",
            "measure_field": "hours",
            "start": "2026-03-02",
            "span": "week",
            "step": "day",
        }
        values.update(kwargs)
        model = self.demo.with_context(lang=lang) if lang else self.demo
        return model.soft_grid_read(**values)

    def _week_start_day(self, day):
        """Return the first day of the week containing ``day`` in the env language."""
        first_week_day = int(get_lang(self.env).week_start) - 1
        return day - timedelta(days=(day.weekday() - first_week_day) % 7)

    def test_week_matrix(self):
        data = self._read()
        first_day = self._week_start_day(date(2026, 3, 2))
        self.assertEqual(
            [column["key"] for column in data["columns"]],
            [
                (first_day + timedelta(days=offset)).isoformat() for offset in range(7)
            ],
        )
        self.assertEqual(data["range"]["start"], first_day.isoformat())
        self.assertEqual(data["range"]["label"], "W10 2026")
        self.assertEqual(len(data["rows"]), 2, "Only rows with records are displayed")
        self.assertEqual(
            [row["label"] for row in data["rows"]], ["Alice Grid", "Bob Grid"]
        )
        alice, bob = data["rows"]
        self.assertEqual(alice["cells"]["2026-03-02"]["value"], 2.0)
        self.assertEqual(alice["cells"]["2026-03-04"]["value"], 1.0)
        self.assertEqual(alice["cells"]["2026-03-03"]["value"], 0.0)
        self.assertEqual(alice["total"], 3.0)
        self.assertEqual(bob["cells"]["2026-03-04"]["value"], 3.0)
        self.assertEqual(bob["total"], 3.0, "Records outside the period are ignored")
        self.assertEqual(data["column_totals"]["2026-03-04"], 4.0)
        self.assertEqual(data["column_totals"]["2026-03-03"], 0.0)
        self.assertAlmostEqual(data["grand_total"], 6.0)
        self.assertFalse(data["empty"])
        self.assertFalse(data["truncated"])
        for column in data["columns"]:
            day = date.fromisoformat(column["key"])
            self.assertEqual(column["is_weekend"], day.weekday() >= 5)

    def test_cell_domain_selects_the_cell_records(self):
        data = self._read()
        alice, __ = data["rows"]
        cell = alice["cells"]["2026-03-04"]
        records = self.demo.search(cell["domain"])
        self.assertEqual(records, self.line_alice_wednesday)
        self.assertEqual(cell["count"], 1)

        empty_cell = alice["cells"]["2026-03-05"]
        self.assertEqual(empty_cell["value"], 0.0)
        self.assertFalse(self.demo.search(empty_cell["domain"]))

    def test_total_matches_displayed_cells(self):
        data = self._read()
        total = sum(
            cell["value"] for row in data["rows"] for cell in row["cells"].values()
        )
        self.assertAlmostEqual(total, data["grand_total"])
        column_sum = sum(data["column_totals"].values())
        self.assertAlmostEqual(column_sum, data["grand_total"])

    def test_readonly_measure(self):
        data = self._read(readonly_field="planned_hours")
        alice = data["rows"][0]
        self.assertEqual(alice["cells"]["2026-03-02"]["readonly"], 8.0)
        self.assertEqual(alice["cells"]["2026-03-04"]["readonly"], 4.0)

    def test_grid_update_cell_adds_the_difference(self):
        data = self._read()
        cell = data["rows"][0]["cells"]["2026-03-04"]
        self.demo.grid_update_cell(cell["domain"], "hours", 2.0)
        self.assertEqual(self.line_alice_wednesday.hours, 3.0)
        updated = self._read()
        self.assertEqual(updated["rows"][0]["cells"]["2026-03-04"]["value"], 3.0)
        self.assertAlmostEqual(updated["grand_total"], 8.0)

    def test_grid_update_cell_keeps_the_cell_total_when_several_records(self):
        second = self._line(self.alice, "2026-03-04", 0.5)
        data = self._read()
        cell = data["rows"][0]["cells"]["2026-03-04"]
        self.assertEqual(cell["value"], 1.5)
        self.assertEqual(cell["count"], 2)
        self.demo.grid_update_cell(cell["domain"], "hours", 1.0)
        updated = self._read()
        self.assertEqual(updated["rows"][0]["cells"]["2026-03-04"]["value"], 2.5)
        hours = [self.line_alice_wednesday.hours, second.hours]
        self.assertAlmostEqual(sum(hours), 2.5)
        self.assertEqual(sorted(hours), [1.0, 1.5], "The whole diff goes to one record")

    def test_grid_update_cell_without_record(self):
        data = self._read()
        empty_cell = data["rows"][0]["cells"]["2026-03-05"]
        with self.assertRaises(UserError):
            self.demo.grid_update_cell(empty_cell["domain"], "hours", 1.0)

    def test_value_columns(self):
        data = self._read(col_field="category", start=False)
        self.assertFalse(data["range"]["temporal"])
        self.assertEqual([column["key"] for column in data["columns"]], ["development"])
        alice = data["rows"][0]
        self.assertEqual(alice["cells"]["development"]["value"], 3.0)
        self.assertEqual(data["grand_total"], 11.0, "All records are aggregated")

    def test_many2many_column(self):
        tag_a = self.env["res.partner.category"].create({"name": "Grid Tag A"})
        tag_b = self.env["res.partner.category"].create({"name": "Grid Tag B"})
        line = self._line(self.alice, "2026-03-03", 2.5)
        line.tag_ids = [(6, 0, [tag_a.id, tag_b.id])]
        data = self._read(col_field="tag_ids", start=False)
        keys = [column["key"] for column in data["columns"]]
        self.assertIn(str(tag_a.id), keys, "one column per tag")
        self.assertIn(str(tag_b.id), keys)
        self.assertIn("false", keys, "lines without tags get their own column")
        alice = data["rows"][0]
        self.assertEqual(alice["cells"][str(tag_a.id)]["value"], 2.5)
        self.assertEqual(alice["cells"][str(tag_b.id)]["value"], 2.5)
        self.assertEqual(alice["cells"]["false"]["value"], 3.0)
        # The cell domain must select the tagged line only.
        self.assertEqual(
            self.demo.search(alice["cells"][str(tag_a.id)]["domain"]), line
        )

    def test_boolean_column_keys(self):
        """Boolean column keys are the strings JavaScript's String() produces."""
        partner_true = self.env["res.partner"].create(
            {"name": "Grid Bool True", "is_company": True}
        )
        partner_false = self.env["res.partner"].create(
            {"name": "Grid Bool False", "is_company": False}
        )
        data = self.env["res.partner"].soft_grid_read(
            [("id", "in", [partner_true.id, partner_false.id])],
            ["country_id"],
            "is_company",
            "id",
        )
        columns = {column["key"]: column for column in data["columns"]}
        self.assertEqual(set(columns), {"true", "false"})
        row = data["rows"][0]
        self.assertEqual(row["cells"]["true"]["count"], 1)
        self.assertEqual(row["cells"]["false"]["count"], 1)
        self.assertAlmostEqual(data["column_totals"]["true"], float(partner_true.id))
        self.assertAlmostEqual(data["column_totals"]["false"], float(partner_false.id))
        self.assertEqual(columns["true"]["domain"], [("is_company", "=", True)])

    def test_value_columns_row_limit(self):
        carol = self.env["res.partner"].create({"name": "Carol Grid"})
        self._line(self.alice, "2026-03-04", 1.0, category="support")
        self._line(self.bob, "2026-03-04", 2.0, category="analysis")
        self._line(carol, "2026-03-04", 3.0, category="analysis")
        data = self._read(col_field="category", start=False, row_limit=2)
        self.assertEqual(
            [column["key"] for column in data["columns"]],
            ["analysis", "development", "support"],
        )
        self.assertTrue(data["truncated"])
        self.assertEqual(data["row_limit"], 2)
        self.assertEqual(len(data["rows"]), 2)
        for row in data["rows"]:
            self.assertEqual(set(row["cells"]), {"analysis", "development", "support"})
        full = self._read(col_field="category", start=False, row_limit=10)
        self.assertFalse(full["truncated"])
        self.assertEqual(len(full["rows"]), 3)
        self.assertAlmostEqual(full["column_totals"]["analysis"], 5.0)
        self.assertAlmostEqual(full["column_totals"]["development"], 11.0)
        self.assertAlmostEqual(full["column_totals"]["support"], 1.0)

    def test_week_step_columns_follow_the_language(self):
        self._line(self.alice, "2026-06-01", 4.0)
        data = self._read(start="2026-06-01", span="month", step="week")
        period_start = date(2026, 6, 1)
        expected_first = self._week_start_day(period_start)
        first_column = data["columns"][0]
        self.assertEqual(first_column["key"], expected_first.isoformat())
        self.assertEqual(first_column["domain"][0], ("date", ">=", "2026-06-01"))
        row = data["rows"][0]
        self.assertEqual(row["cells"][first_column["key"]]["value"], 4.0)
        self.assertAlmostEqual(data["grand_total"], 4.0)

    def test_invalid_readonly_field(self):
        with self.assertRaises(UserError):
            self._read(readonly_field="name")

    def test_unstored_field_is_rejected(self):
        partners = self.env["res.partner"]
        self.assertFalse(partners._fields["display_name"].store)
        with self.assertRaises(UserError):
            partners.soft_grid_read([], ["display_name"], "category_id", "id")

    def test_integer_measure(self):
        data = self._read(measure_field="id")
        self.assertEqual(data["measure"]["type"], "integer")
        self.assertEqual(data["measure"]["digits"], 0)
        self.assertEqual(
            data["rows"][0]["cells"]["2026-03-02"]["value"],
            float(self.line_alice_monday.id),
        )
        # Same path on a core model, with a non temporal column.
        partners = self.env["res.partner"]
        result = partners.soft_grid_read(
            [("id", "!=", False)], ["country_id"], "category_id", "color"
        )
        self.assertEqual(result["measure"]["type"], "integer")

    def test_month_span(self):
        data = self._read(start="2026-03-01", span="month", step="day")
        self.assertEqual(len(data["columns"]), 31)
        self.assertEqual(data["columns"][0]["key"], "2026-03-01")
        self.assertEqual(data["columns"][-1]["key"], "2026-03-31")
        self.assertEqual(data["column_totals"]["2026-03-10"], 5.0)
        self.assertEqual(data["column_totals"]["2026-03-01"], 0.0)

    def test_year_span_step_month(self):
        data = self._read(start="2026-01-01", span="year", step="month")
        self.assertEqual(len(data["columns"]), 12)
        self.assertEqual(data["column_totals"]["2026-03-01"], 11.0)

    def test_labels_follow_the_language(self):
        """Period and value labels are translated (they used to break tests)."""
        if not self.env["res.lang"].search(
            [("code", "=", "tr_TR"), ("active", "=", True)], limit=1
        ):
            self.skipTest("Turkish is not an active language of this database")
        params = {"start": "2026-03-01", "span": "month", "step": "day"}
        english = self._read(lang="en_US", **params)
        turkish = self._read(lang="tr_TR", **params)
        self.assertEqual(english["range"]["label"], "March 2026")
        self.assertEqual(turkish["range"]["label"], "Mart 2026")
        self.assertEqual(len(english["columns"]), len(turkish["columns"]))
        english_cols = self._read(col_field="category", start=False, lang="en_US")
        turkish_cols = self._read(col_field="category", start=False, lang="tr_TR")
        self.assertEqual(
            [column["label"] for column in english_cols["columns"]], ["Development"]
        )
        self.assertEqual(
            [column["key"] for column in turkish_cols["columns"]], ["development"]
        )

    def test_row_limit(self):
        third = self.env["res.partner"].create({"name": "Carol Grid"})
        self._line(third, "2026-03-04", 1.0)
        limited = self._read(row_limit=2)
        self.assertTrue(limited["truncated"])
        self.assertEqual(limited["row_limit"], 2)
        self.assertEqual(
            [row["label"] for row in limited["rows"]], ["Alice Grid", "Bob Grid"]
        )
        full = self._read(row_limit=10)
        self.assertFalse(full["truncated"])
        self.assertEqual(len(full["rows"]), 3)
        self.assertAlmostEqual(full["grand_total"], 7.0)

    def test_invalid_row_limit(self):
        with self.assertRaises(UserError):
            self._read(row_limit=0)

    def test_domain_filter(self):
        data = self._read(domain=[("partner_id", "=", self.bob.id)])
        self.assertEqual([row["label"] for row in data["rows"]], ["Bob Grid"])
        self.assertEqual(data["grand_total"], 3.0)

    def test_invalid_measure(self):
        with self.assertRaises(UserError):
            self._read(measure_field="name")

    def test_missing_row_field(self):
        with self.assertRaises(UserError):
            self._read(row_fields=["unknown_field"])

    def test_date_cannot_be_a_row(self):
        with self.assertRaises(UserError):
            self._read(row_fields=["date"])

    def test_grid_view_is_valid(self):
        view = self.env["ir.ui.view"].create(
            {
                "name": "test.grid",
                "model": "soft.grid.demo",
                "type": "grid",
                "arch": """
                    <grid editable="1">
                        <field name="partner_id" type="row"/>
                        <field name="date" type="col">
                            <range name="week" string="Week" span="week"
                                   step="day" default="1"/>
                        </field>
                        <field name="hours" type="measure"/>
                    </grid>
                """,
            },
        )
        self.assertEqual(view.type, "grid")
        self.assertEqual(self.demo.get_view(view.id, "grid")["arch"], view.arch)

    def test_invalid_grid_view_is_rejected(self):
        with self.assertRaises(ValidationError):
            self.env["ir.ui.view"].create(
                {
                    "name": "test.grid.invalid",
                    "model": "soft.grid.demo",
                    "type": "grid",
                    "arch": """
                        <grid>
                            <field name="partner_id" type="row"/>
                            <field name="date" type="col"/>
                        </grid>
                    """,
                },
            )
