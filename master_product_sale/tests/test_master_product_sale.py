# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestMasterProductSale(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env["res.partner"].create(
            {"name": "Master Product Sale Customer"}
        )

    def test_01_sale_extensions_are_registered(self):
        order_fields = self.env["sale.order"]._fields
        for field_name in (
            "master_product_id",
            "sale_bank_id",
            "master_order_delivery",
            "master_payment_method",
            "product_standard_features",
            "product_capacity_information",
        ):
            self.assertIn(field_name, order_fields)

        self.assertTrue(
            self.env.ref("master_product_sale.model_sale_bank_template")
        )

    def test_02_high_priority_bank_template_is_the_default(self):
        bank = self.env["sale.bank.template"].create(
            {
                "name": "Primary Bank",
                "bank": "<p>Primary bank account</p>",
                "priority": "1",
            }
        )
        order = self.env["sale.order"].create({"partner_id": self.partner.id})
        self.assertEqual(order.sale_bank_id, bank)
