from odoo import fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools.translate import html_translate


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    gtip_code = fields.Char(string='GTIP Code')
    proforma_name = fields.Char(string='Proforma Name')
    product_model = fields.Char(string='Product Model')
    product_parts = fields.Char(string='Product Parts')
    product_brand = fields.Char(string='Product Brand')
    product_year = fields.Char(string='Product Model/Year')
   
    # insurance = fields.Char(string='Insurance')
    # expenses = fields.Char(string='Expenses')
    # delays = fields.Char(string='Delays')

    featured_features = fields.Html(string='Featured Features', translate=True, sanitize=True)
    standard_features = fields.Html(string='Standard Features', translate=True, sanitize=True)
    capacity_information = fields.Html(string='Capacity Information', translate=True)
    installation_info = fields.Html(string='Installation Info', translate=True)
    origin_id = fields.Many2one('res.country', string='Country of Origin')
    product_kind = fields.Selection(
        [('machine', 'Machine'), ('part', 'Part'), ('opt', 'Option'), ('service', 'Service'), ('consu', 'Consumable')],
        string='Product Kind')
