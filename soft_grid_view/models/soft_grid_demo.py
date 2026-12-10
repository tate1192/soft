# Copyright 2026 Softteknik Bilisim
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html).

from odoo import fields, models


class SoftGridDemo(models.Model):
    """Timesheet like model used to demonstrate and test the grid view."""

    _name = "soft.grid.demo"
    _description = "Grid View Demo Line"
    _order = "date desc, id desc"

    name = fields.Char(default="/", required=True)
    partner_id = fields.Many2one(
        "res.partner",
        string="Employee",
        required=True,
        ondelete="cascade",
    )
    date = fields.Date(default=fields.Date.context_today, required=True)
    category = fields.Selection(
        [
            ("analysis", "Analysis"),
            ("development", "Development"),
            ("support", "Support"),
        ],
        default="development",
        required=True,
    )
    hours = fields.Float(default=0.0)
    planned_hours = fields.Float(string="Planned Hours")
    tag_ids = fields.Many2many("res.partner.category", string="Tags")
