from odoo import fields, models


class OrderInvoiceStockType(models.Model):
    _name = "order.invoice.stock.type"
    _description = "Order Invoice/Stock Type"
    _order = "sequence, id"

    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    name = fields.Char(required=True)
    company_id = fields.Many2one(
        comodel_name="res.company", string="Company", required=True,
        default=lambda self: self.env.company,
    )


class OrderModelYear(models.Model):
    _name = "order.model.year"
    _description = "Order Model Year"
    _order = "sequence, id"

    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    name = fields.Char(required=True)
    company_id = fields.Many2one(
        comodel_name="res.company", string="Company", required=True,
        default=lambda self: self.env.company,
    )


class OrderStockEntrepot(models.Model):
    _name = "order.stock.entrepot"
    _description = "Order Entrepot"
    _order = "sequence, id"

    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    name = fields.Char(required=True)
    company_id = fields.Many2one(
        comodel_name="res.company", string="Company", required=True,
        default=lambda self: self.env.company,
    )
