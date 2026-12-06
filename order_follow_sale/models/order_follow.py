from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class OrderFollow(models.Model):
    _inherit = 'order.follow'

    sale_id = fields.Many2one(
        'sale.order', string='Sales Order', tracking=True,
        index=True, ondelete='set null', check_company=True,
    )
    sale_user_id = fields.Many2one(
        'res.users', string='Salesperson',
        related='sale_id.user_id', store=True, readonly=True,
    )
    sale_line_id = fields.Many2one(
        'sale.order.line', string='Sales Line',
        domain="[('order_id', '=', sale_id)]", ondelete='set null',
    )

    @api.constrains('sale_id', 'sale_line_id')
    def _check_sale_line(self):
        for record in self:
            if (
                record.sale_line_id
                and record.sale_line_id.order_id != record.sale_id
            ):
                raise ValidationError(
                    _("The sales line must belong to the selected sales order.")
                )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            sale_id = vals.get('sale_id')
            if sale_id and not vals.get('partner_id'):
                sale = self.env['sale.order'].browse(sale_id)
                vals['partner_id'] = sale.partner_id.id
        return super().create(vals_list)

    def write(self, vals):
        if 'sale_id' in vals and 'partner_id' not in vals:
            sale_id = vals.get('sale_id')
            if sale_id:
                vals = dict(vals)
                sale = self.env['sale.order'].browse(sale_id)
                vals['partner_id'] = sale.partner_id.id
        return super().write(vals)

    @api.onchange('sale_id')
    def _onchange_sale_id(self):
        for record in self:
            if record.sale_id:
                record.partner_id = record.sale_id.partner_id
                if record.sale_line_id.order_id != record.sale_id:
                    record.sale_line_id = False
            else:
                record.sale_line_id = False
