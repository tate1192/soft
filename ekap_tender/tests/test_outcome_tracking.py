from odoo import Command, fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestOutcomeTracking(TransactionCase):
    """Outcome fields, the price gap and the sale order of a won tender."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Tender = cls.env["ekap.tender"]
        cls.uom = cls.env.ref("uom.product_uom_unit")
        cls.authority = cls.env["res.partner"].create(
            {"name": "Outcome Municipality", "is_company": True}
        )

    def _tender(self, **vals):
        defaults = {
            "partner_id": self.authority.id,
            "tender_type": "works",
            "approximate_cost": 1_000_000,
        }
        defaults.update(vals)
        return self.Tender.create(defaults)

    def _bid(self, tender, price=500_000, submit=True):
        if not tender.item_ids:
            tender.write(
                {
                    "item_ids": [
                        Command.create(
                            {
                                "name": "Work item",
                                "uom_id": self.uom.id,
                                "quantity": 1,
                                "authority_unit_price": price,
                            }
                        )
                    ]
                }
            )
        bid = self.env["ekap.bid"].create({"tender_id": tender.id})
        bid.action_generate_lines()
        bid.line_ids[0].offer_unit_price = price
        bid.line_ids.flush_recordset()
        if submit:
            bid.action_submit()
        return bid

    def test_gap_is_negative_when_our_bid_is_higher(self):
        tender = self._tender()
        self._bid(tender, 520_000)
        tender.write({"winning_bid_amount": 500_000})

        self.assertAlmostEqual(tender.price_gap, -20_000, places=2)
        self.assertAlmostEqual(tender.price_gap_percent, -4.0, places=2)

    def test_gap_is_positive_when_our_bid_is_lower(self):
        tender = self._tender()
        self._bid(tender, 450_000)
        tender.write({"winning_bid_amount": 500_000})

        self.assertAlmostEqual(tender.price_gap, 50_000, places=2)
        self.assertAlmostEqual(tender.price_gap_percent, 10.0, places=2)

    def test_gap_is_zero_without_a_winning_bid_or_our_bid(self):
        tender = self._tender()
        self.assertEqual(tender.price_gap, 0.0)
        self.assertEqual(tender.price_gap_percent, 0.0)

        self._bid(tender, 500_000)
        self.assertEqual(tender.price_gap, 0.0)

    def test_draft_bid_does_not_count_in_the_gap(self):
        tender = self._tender()
        self._bid(tender, 100_000, submit=False)
        tender.winning_bid_amount = 500_000

        self.assertEqual(tender.price_gap, 0.0)
        self.assertEqual(tender.price_gap_percent, 0.0)

    def test_cancelled_bid_does_not_affect_the_gap(self):
        tender = self._tender()
        self._bid(tender, 400_000, submit=False).action_cancel()
        self._bid(tender, 500_000)
        tender.winning_bid_amount = 480_000

        self.assertAlmostEqual(tender.price_gap, -20_000, places=2)

    def test_result_fields_cannot_be_negative(self):
        tender = self._tender()
        with self.assertRaises(ValidationError):
            tender.our_rank = -1
        with self.assertRaises(ValidationError):
            tender.winning_bid_amount = -100

    def test_a_won_bid_fills_the_result_date_and_winning_bid(self):
        tender = self._tender()
        bid = self._bid(tender, 450_000)
        bid.action_won()

        self.assertEqual(tender.state, "won")
        self.assertEqual(tender.winning_firm, bid.company_id.name)
        self.assertAlmostEqual(tender.winning_bid_amount, 450_000, places=2)
        self.assertEqual(tender.result_date, fields.Date.context_today(bid))
        self.assertEqual(tender.is_won, 1)
        self.assertEqual(tender.is_lost, 0)
        # our own bid is the winning bid, so the gap is zero
        self.assertAlmostEqual(tender.price_gap, 0.0, places=2)

    def test_a_won_bid_keeps_the_result_typed_from_the_notice(self):
        tender = self._tender(
            winning_firm="Manual Entry Ltd",
            winning_bid_amount=480_000,
            result_date="2026-11-20",
        )
        bid = self._bid(tender, 450_000)
        bid.action_won()

        self.assertEqual(tender.winning_firm, "Manual Entry Ltd")
        self.assertAlmostEqual(tender.winning_bid_amount, 480_000, places=2)
        self.assertEqual(tender.result_date, fields.Date.to_date("2026-11-20"))

    def test_a_lost_bid_fills_the_result_date(self):
        tender = self._tender()
        bid = self._bid(tender, 450_000)
        bid.action_lost()

        self.assertEqual(tender.state, "lost")
        self.assertEqual(tender.result_date, fields.Date.context_today(bid))
        self.assertEqual(tender.is_lost, 1)
        self.assertEqual(tender.is_won, 0)

    def test_create_sale_order_from_a_won_tender(self):
        tender = self._tender(state="won", contract_price=800_000)
        result = tender.action_create_sale_order()

        order = self.env["sale.order"].browse(result["res_id"])
        self.assertEqual(result["res_model"], "sale.order")
        self.assertEqual(order.partner_id, self.authority)
        self.assertEqual(order.ekap_tender_id, tender)
        self.assertEqual(order.origin, tender.name)
        self.assertEqual(
            order.order_line.product_id,
            self.env.ref("ekap_tender.product_ekap_tender_award"),
        )
        self.assertAlmostEqual(order.order_line.price_unit, 800_000, places=2)
        self.assertAlmostEqual(order.amount_untaxed, 800_000, places=2)
        self.assertEqual(tender.sale_order_count, 1)
        self.assertAlmostEqual(tender.sale_order_amount, 800_000, places=2)

    def test_create_sale_order_falls_back_to_the_winning_bid(self):
        tender = self._tender(state="won", winning_bid_amount=700_000)
        result = tender.action_create_sale_order()

        order = self.env["sale.order"].browse(result["res_id"])
        self.assertAlmostEqual(order.order_line.price_unit, 700_000, places=2)

    def test_create_sale_order_guards(self):
        lost = self._tender(state="lost", contract_price=800_000)
        with self.assertRaises(UserError):
            lost.action_create_sale_order()

        won = self._tender(state="won", contract_price=800_000)
        won.partner_id = False
        with self.assertRaises(UserError):
            won.action_create_sale_order()

        won.partner_id = self.authority
        won.action_create_sale_order()
        with self.assertRaises(UserError):
            won.action_create_sale_order()

    def test_the_outcome_fields_are_on_the_tender_form(self):
        arch = str(self.env.ref("ekap_tender.view_ekap_tender_form").arch)
        self.assertIn('name="partner_id"', arch)
        self.assertIn('name="our_rank"', arch)
        self.assertIn('name="winning_bid_amount"', arch)
        self.assertIn('name="result_date"', arch)
        self.assertIn('name="loss_reason"', arch)
        self.assertIn('name="price_gap"', arch)
        self.assertIn('name="action_create_sale_order"', arch)
        self.assertIn('name="action_open_sale_orders"', arch)
        self.assertIn("state not in ('lost', 'cancelled')", arch)

    def test_the_analysis_views_are_installed(self):
        pivot = str(self.env.ref("ekap_tender.view_ekap_tender_pivot").arch)
        self.assertIn('name="partner_id"', pivot)
        self.assertIn('name="winning_firm"', pivot)
        self.assertIn('name="loss_reason"', pivot)
        self.assertIn('name="is_won"', pivot)
        self.assertIn('name="price_gap"', pivot)
        graph = str(self.env.ref("ekap_tender.view_ekap_tender_graph").arch)
        self.assertIn('name="result_date"', graph)
        menu = self.env.ref("ekap_tender.menu_ekap_tender_analysis")
        self.assertEqual(
            menu.action, self.env.ref("ekap_tender.action_ekap_tender_analysis")
        )
        search = str(self.env.ref("ekap_tender.view_ekap_tender_search").arch)
        self.assertIn("'group_by': 'winning_firm'", search)
        self.assertIn("'group_by': 'loss_reason'", search)
        self.assertIn("'group_by': 'partner_id'", search)

    def test_the_sale_order_form_shows_the_tender(self):
        arch = str(self.env.ref("ekap_tender.view_sale_order_form_ekap_tender").arch)
        self.assertIn('name="ekap_tender_id"', arch)
