# Part of Softteknik Bilişim. See LICENSE file for copyright and licensing details.

from odoo import fields, models


class L10nTrTaxOffice(models.Model):
    _name = "l10n_tr.tax.office"
    _description = "Turkish Tax Office"
    _order = "state_id, code, name"

    name = fields.Char(
        string="Name",
        required=True,
        help="The official name of the tax office, e.g. 'Maslak Vergi Dairesi "
        "Müdürlüğü'.",
    )
    code = fields.Integer(
        string="Code",
        required=True,
        index=True,
        help="Official GIB tax office code submitted on e-Invoice and "
        "e-Dispatch documents.",
    )
    state_id = fields.Many2one(
        comodel_name="res.country.state",
        string="Province",
        required=True,
        ondelete="restrict",
        index=True,
        domain="[('country_id.code', '=', 'TR')]",
        help="Turkish province (il) the tax office belongs to.",
    )
    state_code = fields.Char(
        string="Province Code",
        related="state_id.code",
        store=True,
        index=True,
    )

    _code_state_uniq = models.Constraint(
        "unique (code, state_id)",
        "A tax office code can appear only once within a province!",
    )
