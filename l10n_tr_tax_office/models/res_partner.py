# Part of Softteknik Bilişim. See LICENSE file for copyright and licensing details.

from odoo import fields, models


class ResPartner(models.Model):
    _inherit = "res.partner"

    l10n_tr_tax_office_id = fields.Many2one(
        comodel_name="l10n_tr.tax.office",
        string="Tax Office",
        ondelete="restrict",
        help="Official Turkish tax office (vergi dairesi) the partner is "
        "registered with; required on e-Invoice documents.",
    )
