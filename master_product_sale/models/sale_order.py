# Copyright 2026 - Today Softteknik (<https://www.softteknik.com>)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from odoo import _, api, fields, models
from odoo.exceptions import UserError

#: Group granted by the "Edit Order Date" toggle of the Sales settings page.
EDIT_ORDER_DATE_GROUP = "master_product_sale.group_master_sale_edit_order_date"


class SaleOrder(models.Model):
    _inherit = "sale.order"

    def _default_sale_bank_id(self):
        return self.env["sale.bank.template"].search(
            [("priority", "=", "1")], limit=1
        ).id

    master_product_id = fields.Many2one("product.product", string="Master Product")
    sale_bank_id = fields.Many2one(
        "sale.bank.template",
        string="Bank Name",
        default=_default_sale_bank_id,
    )
    master_order_delivery = fields.Char(string="Delivery Time")
    master_payment_method = fields.Char(string="Payment Method")
    product_standard_features = fields.Html(
        string="Standard Features", translate=True, sanitize=True
    )
    product_capacity_information = fields.Html(
        string="Capacity Information", translate=True, sanitize=True
    )
    master_sale_can_edit_order_date = fields.Boolean(
        string="Can Edit Order Date",
        compute="_compute_master_sale_can_edit_order_date",
        help="Whether the current user may change the order date of a "
        "confirmed order; drives the readonly modifier of the Order Date "
        "field on the form.",
    )

    @api.onchange("order_line")
    def _compute_master_product(self):
        for order in self:
            order.product_standard_features = False
            order.product_capacity_information = False
            order.master_product_id = False

            products = order.order_line.mapped("product_id")
            target_template = next(
                (
                    product.product_tmpl_id
                    for product in products
                    if product.product_tmpl_id.product_kind == "machine"
                ),
                False,
            )
            if not target_template:
                continue

            master_product = products.filtered(
                lambda product, tmpl=target_template: product.product_tmpl_id == tmpl
            )
            if master_product:
                order.master_product_id = master_product[0].id
                order.product_standard_features = target_template.standard_features
                order.product_capacity_information = (
                    target_template.capacity_information
                )

    @api.depends_context("uid")
    def _compute_master_sale_can_edit_order_date(self):
        """Reflect the current user's edit-order-date group membership."""
        can_edit = self.env.user.has_group(EDIT_ORDER_DATE_GROUP)
        for order in self:
            order.master_sale_can_edit_order_date = can_edit

    def write(self, vals):
        # A confirmed order's date is locked unless the user holds the group.
        # Check before super() so RPC, imports and server actions are covered.
        if "date_order" in vals and not self.env.user.has_group(
            EDIT_ORDER_DATE_GROUP
        ):
            new_date = fields.Datetime.to_datetime(vals["date_order"])
            if any(
                order.state == "sale" and order.date_order != new_date
                for order in self
            ):
                raise UserError(
                    _(
                        "You are not allowed to change the order date of a "
                        "confirmed order. Enable 'Edit Order Date' in the "
                        "Sales settings or ask an administrator."
                    )
                )
        return super().write(vals)
