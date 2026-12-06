from odoo import fields, models


class StockLot(models.Model):
    _inherit = 'stock.lot'

    order_follow_id = fields.Many2one(
        'order.follow', string='Order Follow',
        index=True, copy=False, readonly=True,
    )


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    order_follow_id = fields.Many2one(
        'order.follow', string='Order Follow',
        index=True, copy=False,
    )
