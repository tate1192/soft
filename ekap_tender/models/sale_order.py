from odoo import fields, models


class SaleOrder(models.Model):
    _inherit = "sale.order"

    ekap_tender_id = fields.Many2one(
        "ekap.tender",
        string="EKAP Tender",
        copy=False,
        index=True,
        ondelete="set null",
        help="Tender this sale order was created from (tenders awarded to us).",
    )
