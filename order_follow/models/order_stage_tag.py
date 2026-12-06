from random import randint

from odoo import fields, models


class OrderFollowTags(models.Model):
    _name = "order.follow.tags"
    _description = "Order Follow Tags"

    def _get_default_color(self):
        return randint(1, 11)

    name = fields.Char('Tag Name', required=True)
    color = fields.Integer(string='Color Index', default=_get_default_color)
    company_id = fields.Many2one(
        comodel_name="res.company", string="Company", required=True,
        default=lambda self: self.env.company,
    )

    _name_uniq = models.Constraint(
        'unique (name, company_id)',
        "Tag name already exists!",
    )
