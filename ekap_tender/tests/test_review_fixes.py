from odoo import Command, fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestReviewFixes(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.uom = cls.env.ref("uom.product_uom_unit").copy({"name": "Ay"})
        cls.rate = cls.env["ekap.labor.rate"].create(
            {
                "gross_minimum_wage": 20_002.50,
                "date_from": "2026-01-01",
                "source": "Test decision",
            }
        )
        cls.authority = cls.env["res.partner"].create(
            {"name": "Test Municipality", "is_company": True}
        )

    def _tender(self, **vals):
        defaults = {
            "tender_no": "2026/900001",
            "partner_id": self.authority.id,
            "tender_type": "services",
            "approximate_cost": 1_000_000,
            "limit_value": 900_000,
            "limit_value_source": "contracting_authority",
        }
        defaults.update(vals)
        return self.env["ekap.tender"].create(defaults)

    def _bid(self, tender, price=50_000, quantity=10):
        if not tender.item_ids:
            tender.write(
                {
                    "item_ids": [
                        Command.create(
                            {
                                "name": "Test item",
                                "uom_id": self.uom.id,
                                "quantity": quantity,
                                "authority_unit_price": price,
                            }
                        )
                    ]
                }
            )
        bid = self.env["ekap.bid"].create(
            {"tender_id": tender.id, "company_id": tender.company_id.id}
        )
        bid.action_generate_lines()
        return bid

    def test_parameters_are_read_on_the_tender_rate_date(self):
        company = self.env["res.company"].create({"name": "Rate Date Co"})
        self.env["ekap.parameter"].create(
            {
                "code": "PROVISIONAL_SECURITY",
                "value": 0.05,
                "date_from": "2026-01-01",
                "source": "Test company rate",
                "company_id": company.id,
            }
        )
        tender = self._tender(company_id=company.id, rate_date="2025-06-01")
        bid = self._bid(tender, price=100, quantity=10)
        self.assertAlmostEqual(bid.provisional_security, 30.0, places=2)

        tender.rate_date = "2026-06-01"
        self.assertAlmostEqual(bid.provisional_security, 50.0, places=2)

    def test_wizard_does_not_compute_a_limit_value_for_goods_or_consultancy(self):
        tender = self._tender(tender_type="goods")
        wizard = (
            self.env["ekap.limit.value.wizard"]
            .with_context(default_tender_id=tender.id)
            .create(
                {
                    "tender_id": tender.id,
                    "approximate_cost": 1_000_000,
                    "bid_text": "900000",
                }
            )
        )
        self.assertEqual(wizard.limit_value, 0.0)
        self.assertIn("no limit value formula", wizard.result_html)
        with self.assertRaises(ValidationError):
            wizard.action_apply()

    def test_wizard_invalid_input_does_not_raise_from_compute(self):
        tender = self._tender(tender_type="works")
        wizard = (
            self.env["ekap.limit.value.wizard"]
            .with_context(default_tender_id=tender.id)
            .create(
                {
                    "tender_id": tender.id,
                    "approximate_cost": 1_000_000,
                    "n_coefficient": 1.20,
                    "bid_text": "fifty million",
                }
            )
        )
        self.assertEqual(wizard.limit_value, 0.0)
        self.assertIn("Amount not understood", wizard.result_html)
        with self.assertRaises(UserError):
            self.env["ekap.limit.value.wizard"]._parse_amounts("-100")
        with self.assertRaises(UserError):
            self.env["ekap.limit.value.wizard"]._parse_amounts("nan")

    def test_wizard_coefficient_comes_from_parameters(self):
        company = self.env["res.company"].create({"name": "Wizard Co"})
        self.env["ekap.parameter"].create(
            {
                "code": "WORKS_N_OTHER",
                "value": 1.35,
                "date_from": "2020-01-01",
                "source": "Test coefficient",
                "company_id": company.id,
            }
        )
        tender = self._tender(
            tender_type="works",
            company_id=company.id,
            rate_date="2026-06-01",
        )
        values = (
            self.env["ekap.limit.value.wizard"]
            .with_context(default_tender_id=tender.id)
            .default_get(["n_coefficient"])
        )
        self.assertAlmostEqual(values["n_coefficient"], 1.35, places=4)

    def test_zero_priced_line_is_flagged_by_the_labour_check(self):
        tender = self._tender(personnel_based=True)
        tender.write(
            {
                "item_ids": [
                    Command.create(
                        {
                            "name": "Zero priced item",
                            "uom_id": self.uom.id,
                            "quantity": 1,
                            "authority_unit_price": 0,
                        }
                    ),
                    Command.create(
                        {
                            "name": "Priced item",
                            "uom_id": self.uom.id,
                            "quantity": 1,
                            "authority_unit_price": 100_000,
                        }
                    ),
                ]
            }
        )
        calc = self.env["ekap.labor.calc"].create(
            {"tender_id": tender.id, "rate_id": self.rate.id}
        )
        tender.labor_calc_id = calc
        bid = self._bid(tender)
        self.assertIn("1 item(s)", bid.labor_warning)

    def test_changing_a_parameter_recomputes_the_labour_cost(self):
        company = self.env["res.company"].create({"name": "Labour Param Co"})
        rate = self.env["ekap.labor.rate"].create(
            {
                "gross_minimum_wage": 20_002.50,
                "date_from": "2026-01-01",
                "source": "Test company wage",
                "company_id": company.id,
            }
        )
        meal = self.env["ekap.parameter"].create(
            {
                "code": "MEAL_RATE",
                "value": 0.06,
                "date_from": "2020-01-01",
                "source": "Test meal rate",
                "company_id": company.id,
            }
        )
        calc = self.env["ekap.labor.calc"].create(
            {
                "tender_id": self._tender(company_id=company.id).id,
                "rate_id": rate.id,
                "company_id": company.id,
            }
        )
        first = calc.minimum_unit_cost
        meal.value = 0.10
        self.assertGreater(calc.minimum_unit_cost, first)

    def test_zero_total_and_closed_states_cannot_be_submitted(self):
        tender = self._tender()
        bid = self._bid(tender, price=0)
        with self.assertRaises(UserError):
            bid.action_submit()
        self.assertEqual(bid.state, "draft")

        second_tender = self._tender(tender_no="2026/900002")
        second = self._bid(second_tender)
        second.explanation_ready = True
        second.action_submit()
        with self.assertRaises(UserError):
            second.action_submit()
        with self.assertRaises(UserError):
            bid.action_won()
        second.action_won()
        with self.assertRaises(UserError):
            second.action_cancel()

    def test_discount_over_100_is_refused(self):
        tender = self._tender()
        bid = self._bid(tender)
        with self.assertRaises(ValidationError):
            bid.bulk_discount_rate = 150.0

    def test_reset_draft_clears_submission_and_restores_the_tender(self):
        tender = self._tender()
        bid = self._bid(tender)
        bid.explanation_ready = True
        bid.action_submit()
        self.assertEqual(tender.state, "submitted")
        bid.action_reset_draft()
        self.assertEqual(bid.state, "draft")
        self.assertFalse(bid.submitted_on)
        self.assertFalse(bid.ekey_sent)
        self.assertEqual(tender.state, "in_preparation")

    def test_item_used_by_a_bid_cannot_be_deleted(self):
        tender = self._tender()
        self._bid(tender)
        with self.assertRaises(UserError):
            tender.item_ids[0].unlink()

    def test_bid_line_must_use_an_item_of_the_same_tender(self):
        first = self._tender()
        second = self._tender(tender_no="2026/900003")
        bid = self._bid(first)
        other_item = self.env["ekap.tender.item"].create(
            {
                "tender_id": second.id,
                "name": "Other item",
                "uom_id": self.uom.id,
                "quantity": 1,
                "authority_unit_price": 100,
            }
        )
        with self.assertRaises(ValidationError):
            self.env["ekap.bid.line"].create(
                {
                    "bid_id": bid.id,
                    "item_id": other_item.id,
                    "offer_unit_price": 100,
                }
            )

    def test_minimum_wage_periods_cannot_overlap(self):
        with self.assertRaises(UserError):
            self.env["ekap.labor.rate"].create(
                {
                    "gross_minimum_wage": 25_000.0,
                    "date_from": "2026-02-01",
                    "source": "Overlapping period",
                }
            )

    def test_default_wage_period_is_not_a_future_one(self):
        self.rate.date_to = "2026-12-31"
        self.env["ekap.labor.rate"].create(
            {
                "gross_minimum_wage": 30_000.0,
                "date_from": "2027-01-01",
                "source": "Future period",
            }
        )
        calc = self.env["ekap.labor.calc"].new({})
        self.assertLessEqual(calc.rate_id.date_from, fields.Date.context_today(calc))

    def test_bid_vat_is_computed_from_the_vat_parameter(self):
        tender = self._tender()
        bid = self._bid(tender)
        self.assertAlmostEqual(bid.vat_amount, 100_000.0, places=2)
        self.assertAlmostEqual(bid.total_with_vat, 600_000.0, places=2)

    def test_new_unit_price_analysis_uses_the_new_unit_price_parameters(self):
        analysis = self.env["ekap.analysis"].create(
            {
                "code": "TEST-NUP-1",
                "name": "New unit price test",
                "uom_id": self.uom.id,
                "kind": "new_unit_price",
                "line_ids": [
                    Command.create(
                        {
                            "line_type": "material",
                            "name": "Input",
                            "quantity": 1,
                            "unit_price": 1_000,
                        }
                    )
                ],
            }
        )
        self.assertAlmostEqual(analysis.total_without_profit, 1_000.0, places=2)
        self.assertAlmostEqual(analysis.total_amount, 1_250.0, places=2)

    def test_authority_history_is_filtered_by_company(self):
        company = self.env["res.company"].create({"name": "History Co"})
        self._tender(
            state="lost",
            contract_price=800_000,
            valid_bid_count=3,
        )
        company_tender = self._tender(
            company_id=company.id,
            state="lost",
            contract_price=900_000,
            valid_bid_count=1,
        )
        history = self.env["ekap.tender"]._authority_history(
            self.authority,
            "services",
            company_id=company.id,
        )
        self.assertEqual(history["considered"], 1)
        self.assertEqual(history["used"], 1)
        self.assertIn(company_tender, self.env["ekap.tender"].search([
            ("company_id", "=", company.id),
        ]))

    def test_archived_labour_parameter_keeps_screens_readable_and_blocks_submit(self):
        tender = self._tender(
            personnel_based=True,
            rate_date="2026-06-01",
        )
        calc = self.env["ekap.labor.calc"].create(
            {"tender_id": tender.id, "rate_id": self.rate.id}
        )
        tender.labor_calc_id = calc
        bid = self._bid(tender)
        self.assertFalse(calc.parameter_warning)

        meal = self.env["ekap.parameter"].search(
            [
                ("code", "=", "MEAL_RATE"),
                ("active", "=", True),
                ("company_id", "=", False),
            ]
        )
        meal.write({"active": False})

        self.assertIn("MEAL_RATE", calc.parameter_warning)
        self.assertEqual(calc.minimum_unit_cost, 0.0)
        self.assertIn("MEAL_RATE", bid.labor_warning)
        with self.assertRaises(UserError):
            bid.action_submit()
        self.assertEqual(bid.state, "draft")

    def test_historical_rate_date_uses_parameter_history_fallback(self):
        self.assertAlmostEqual(
            self.env["ekap.parameter"].get_value("VAT", date="2022-06-01"),
            0.18,
            places=4,
        )
        services = self._tender(
            tender_type="services",
            rate_date="2025-06-01",
            limit_value=0,
        )
        values = (
            self.env["ekap.limit.value.wizard"]
            .with_context(default_tender_id=services.id)
            .default_get(["r_coefficient"])
        )
        self.assertAlmostEqual(values["r_coefficient"], 0.78, places=4)
        old_bid = self._bid(services)
        old_bid.action_submit()
        self.assertEqual(old_bid.state, "submitted")

        old_works = self._tender(
            tender_no="2026/900010",
            tender_type="works",
            rate_date="2022-06-01",
            limit_value=0,
        )
        old_works_bid = self._bid(old_works)
        self.assertAlmostEqual(old_works_bid.vat_amount, 90_000.0, places=2)

    def test_reset_draft_only_accepts_submitted_bids(self):
        tender = self._tender(
            tender_no="2026/900011",
            limit_value=0,
        )
        bid = self._bid(tender)
        bid.action_submit()
        bid.action_won()
        with self.assertRaises(UserError):
            bid.action_reset_draft()
        self.assertEqual(bid.state, "won")

        other_tender = self._tender(tender_no="2026/900012", limit_value=0)
        lost_bid = self._bid(other_tender)
        lost_bid.action_submit()
        lost_bid.action_lost()
        with self.assertRaises(UserError):
            lost_bid.action_reset_draft()
        self.assertEqual(lost_bid.state, "lost")

        view = self.env.ref("ekap_tender.view_ekap_bid_form")
        self.assertIn("invisible=\"state != 'submitted'\"", str(view.arch))

    def test_cancelling_submitted_bid_restores_the_tender_state(self):
        tender = self._tender(
            tender_no="2026/900013",
            limit_value=0,
        )
        bid = self._bid(tender)
        bid.action_submit()
        self.assertEqual(tender.state, "submitted")
        bid.action_cancel()
        self.assertEqual(bid.state, "cancelled")
        self.assertEqual(tender.state, "in_preparation")

    def test_tender_unlink_cannot_bypass_submitted_bid_guard(self):
        tender = self._tender(
            tender_no="2026/900014",
            limit_value=0,
        )
        bid = self._bid(tender)
        bid.action_submit()
        with self.assertRaises(UserError):
            tender.unlink()
        self.assertTrue(bid.exists())

    def test_analysis_form_hides_unused_rate_for_new_unit_prices(self):
        view = self.env.ref("ekap_tender.view_ekap_analysis_form")
        self.assertIn(
            "name=\"profit_overhead_rate\" invisible=\"kind == 'new_unit_price'\"",
            str(view.arch),
        )
        analysis = self.env["ekap.analysis"].create(
            {
                "code": "TEST-NUP-2",
                "name": "New unit price hidden rate test",
                "uom_id": self.uom.id,
                "kind": "new_unit_price",
                "profit_overhead_rate": 0.50,
                "line_ids": [
                    Command.create(
                        {
                            "line_type": "material",
                            "name": "Input",
                            "quantity": 1,
                            "unit_price": 1_000,
                        }
                    )
                ],
            }
        )
        self.assertAlmostEqual(analysis.total_amount, 1_250.0, places=2)

    def test_employee_sgk_parameters_are_removed(self):
        selection = dict(
            self.env["ekap.parameter"].fields_get(
                ["code"], ["selection"]
            )["code"]["selection"]
        )
        self.assertNotIn("EMPLOYEE_SOCIAL_SECURITY", selection)
        self.assertNotIn("EMPLOYEE_UNEMPLOYMENT", selection)
        stale = self.env["ekap.parameter"].search(
            [
                (
                    "code",
                    "in",
                    ["EMPLOYEE_SOCIAL_SECURITY", "EMPLOYEE_UNEMPLOYMENT"],
                )
            ]
        )
        self.assertFalse(stale)
