from odoo import fields, models


class OrderFollowUser(models.Model):
    _name = 'order.follow.user'
    _description = 'Order Follow Team'

    name = fields.Char('Team Name', required=True, translate=True)
    active = fields.Boolean(default=True)
    color = fields.Integer(default=0)
    head_id = fields.Many2one('res.users', 'Team Lead')
    member_ids = fields.Many2many('res.users', string="Members")
    company_id = fields.Many2one(
        comodel_name="res.company", string="Company", required=True,
        default=lambda self: self.env.company,
    )
