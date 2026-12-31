# Part of Softteknik Bilişim. See LICENSE file for copyright and licensing details.

from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    l10n_tr_tax_office_id = fields.Many2one(
        related="partner_id.l10n_tr_tax_office_id",
        string="Tax Office",
        readonly=False,
        help="Official Turkish tax office (vergi dairesi) the company is "
        "registered with; required on e-Invoice documents.",
    )
