# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestMasterProductPdfReports(TransactionCase):
    """Smoke tests: every report template must render without QWeb errors."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env["res.partner"].create({"name": "PDF Test Customer"})
        cls.product = cls.env["product.product"].create({"name": "PDF Test Product"})
        cls.order = cls.env["sale.order"].create(
            {
                "partner_id": cls.partner.id,
                "order_line": [
                    (
                        0,
                        0,
                        {
                            "product_id": cls.product.id,
                            "product_uom_qty": 2,
                            "price_unit": 100.0,
                        },
                    )
                ],
            }
        )

    def test_01_all_five_reports_render_html(self):
        for xmlid in (
            "master_product_pdf.master_v1_menu",
            "master_product_pdf.master_v2_menu",
            "master_product_pdf.master_v3_menu",
            "master_product_pdf.sale_agreement_menu",
            "master_product_pdf.sale_proforma_menu",
        ):
            report = self.env.ref(xmlid)
            html, report_type = report._render_qweb_html(
                report.report_name, self.order.ids
            )
            self.assertEqual(report_type, "html")
            self.assertIn(self.order.name, html.decode())

    def test_02_title_follows_order_state(self):
        report_v1 = self.env.ref("master_product_pdf.master_v1_menu")
        report_v3 = self.env.ref("master_product_pdf.master_v3_menu")
        for report in (report_v1, report_v3):
            html, _ = report._render_qweb_html(report.report_name, self.order.ids)
            html = html.decode()
            self.assertIn("Quotation #", html)
            self.assertNotIn("Order #", html)
        self.order.action_confirm()
        for report in (report_v1, report_v3):
            html, _ = report._render_qweb_html(report.report_name, self.order.ids)
            html = html.decode()
            self.assertIn("Order #", html)
            self.assertNotIn("Quotation #", html)
