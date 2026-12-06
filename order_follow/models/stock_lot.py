from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class StockLot(models.Model):
    _inherit = 'stock.lot'

    order_follow_id = fields.Many2one(
        'order.follow', string='Order Follow',
        index=True, copy=False, readonly=True,
    )

    @api.constrains('order_follow_id', 'company_id')
    def _check_order_follow_company(self):
        for lot in self:
            order = lot.order_follow_id
            if (
                lot.company_id
                and order.company_id
                and lot.company_id != order.company_id
            ):
                raise ValidationError(
                    _("The order follow belongs to another company.")
                )


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    order_follow_id = fields.Many2one(
        'order.follow', string='Order Follow',
        index=True, copy=False, check_company=True,
    )
