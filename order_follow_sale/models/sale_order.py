from odoo import _, api, fields, models


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    order_follow_ids = fields.One2many(
        'order.follow', 'sale_id', string='Order Follows', copy=False,
    )
    follow_count = fields.Integer(
        string='Follows', compute='_compute_follow_count', compute_sudo=True,
    )

    @api.depends('order_follow_ids')
    def _compute_follow_count(self):
        for order in self:
            order.follow_count = len(order.order_follow_ids)

    def show_follow(self):
        self.ensure_one()
        return {
            'name': _('Order Follow'),
            'res_model': 'order.follow',
            'view_mode': 'list,form',
            'type': 'ir.actions.act_window',
            'domain': [('sale_id', '=', self.id)],
            'context': {
                'default_sale_id': self.id,
                'default_partner_id': self.partner_id.id,
            },
        }
