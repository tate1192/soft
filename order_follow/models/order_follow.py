from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class OrderFollow(models.Model):
    _name = 'order.follow'
    _description = 'Order Follow'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'sequence, id desc'
    _check_company_auto = True

    def _default_date_deadline(self):
        return fields.Date.context_today(self) + relativedelta(months=3)

    name = fields.Char(
        'Reference', copy=False, index='trigram', readonly=True,
        default=lambda self: _('New'),
    )
    subject = fields.Char('Subject')
    active = fields.Boolean('Active', default=True)
    freight_price = fields.Monetary(
        string='Freight Price', currency_field='freight_currency_id',
    )
    freight_currency_id = fields.Many2one(
        'res.currency', string='Freight Currency',
        default=lambda self: self.env.company.currency_id,
    )
    warehouse_price = fields.Monetary(
        string='Warehouse Price', currency_field='warehouse_currency_id',
    )
    warehouse_currency_id = fields.Many2one(
        'res.currency', string='Warehouse Currency',
        default=lambda self: self.env.company.currency_id,
    )
    port_price = fields.Monetary(
        string='Port Price', currency_field='port_currency_id',
    )
    port_currency_id = fields.Many2one(
        'res.currency', string='Port Currency',
        default=lambda self: self.env.company.currency_id,
    )
    sequence = fields.Integer(default=10)
    description = fields.Html(help="Description to provide more information")
    estimated_date = fields.Date(
        "Estimated Arrival",
        default=lambda self: self._default_date_deadline(),
        tracking=True,
    )
    departure_date = fields.Date(
        string='Departure Date', default=fields.Date.context_today,
    )
    arrival_date = fields.Date(string='Arrival Date')
    color = fields.Integer(default=0)
    product_id = fields.Many2one('product.product', string='Product')
    lot_serial_id = fields.Many2one(
        'stock.lot', string='Serial No', copy=False,
        domain="[('product_id','=', product_id)]",
        check_company=True,
    )
    invoice_type_id = fields.Many2one(
        "order.invoice.stock.type", string="Invoicing Type",
        check_company=True,
    )
    stock_type_id = fields.Many2one(
        "order.invoice.stock.type", string="Stock Type",
        check_company=True,
    )
    model_year_id = fields.Many2one(
        "order.model.year", string="Model Year", check_company=True,
    )
    entrepot_id = fields.Many2one(
        "order.stock.entrepot", string="Order Entrepot", check_company=True,
    )
    partner_id = fields.Many2one(
        'res.partner', 'Customer', index=True, tracking=True,
    )
    supplier_id = fields.Many2one(
        "res.partner", string="Supplier",
        groups="order_follow.group_manager_follow",
    )
    follower_id = fields.Many2one(
        'order.follow.user', string='Follow Team', check_company=True,
    )
    user_id = fields.Many2one(
        'res.users', string='Owner', readonly=True,
        default=lambda self: self.env.user,
    )
    user_ids = fields.Many2many(
        'res.users', relation='order_follow_user_rel',
        column1='order_follow_id', column2='user_id',
        string='Assignees', context={'active_test': False}, tracking=True,
    )
    company_id = fields.Many2one(
        comodel_name="res.company", string="Company",
        default=lambda self: self.env.company,
    )
    tag_ids = fields.Many2many(
        'order.follow.tags', string="Tags", tracking=True,
        check_company=True,
    )
    order_status = fields.Selection(
        [("free", "Free"), ("reserve", "Reserve"), ('sold', 'Sold')],
        tracking=True, string="Order Status", default='free', required=True,
    )
    priority = fields.Selection(
        [('0', 'Low'), ('1', 'High')], default='0', string="Priority",
    )
    status = fields.Selection([
        ('new', 'New'),
        ('under', 'Under Construction'),
        ('on_way', 'On the Way'),
        ('entrepot', 'Entrepot'),
        ('transfer', 'Transfer'),
        ('customs', 'Customs'),
        ('service', 'Service'),
        ('done', 'Done'),
        ('cancel', 'Cancelled'),
    ], string='Status', copy=False, default='new', required=True,
        tracking=True)
    # Customs Declaration
    kap_number = fields.Char(string='Kap Number')
    gross_weight = fields.Float(string='Gross Weight')
    declaration_no = fields.Char(string='Customs Declaration No')

    _lot_uniq = models.Constraint(
        'unique (lot_serial_id)',
        'The related Serial number of the equipment must be unique!',
    )

    @api.onchange('follower_id')
    def _onchange_follower_id(self):
        self.user_ids = self.follower_id.member_ids

    @api.onchange('lot_serial_id')
    def _onchange_lot_serial_id(self):
        if self.lot_serial_id and not self.product_id:
            self.product_id = self.lot_serial_id.product_id

    @api.onchange('product_id')
    def _onchange_product_id(self):
        if self.lot_serial_id and self.lot_serial_id.product_id != self.product_id:
            self.lot_serial_id = False

    @api.constrains('product_id', 'lot_serial_id')
    def _check_lot_product(self):
        for rec in self:
            if (
                rec.lot_serial_id
                and rec.product_id
                and rec.lot_serial_id.product_id != rec.product_id
            ):
                raise ValidationError(
                    _("The serial number must belong to the selected product.")
                )

    # CRUD
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') or vals.get('name') == _('New'):
                vals['name'] = (
                    self.env['ir.sequence'].next_by_code('order.follow')
                    or _('New')
                )
        records = super().create(vals_list)
        for rec, vals in zip(records, vals_list, strict=True):
            if rec.follower_id and 'user_ids' not in vals and not rec.user_ids:
                rec._sync_follower_users()
        records._sync_lot_follow()
        return records

    def write(self, vals):
        follower_changed = 'follower_id' in vals and 'user_ids' not in vals
        old_lots = (
            self.mapped('lot_serial_id')
            if 'lot_serial_id' in vals
            else self.env['stock.lot']
        )
        res = super().write(vals)
        if 'lot_serial_id' in vals:
            if old_lots:
                still_linked = self.sudo().with_context(
                    active_test=False,
                ).search([('lot_serial_id', 'in', old_lots.ids)])
                (old_lots - still_linked.mapped('lot_serial_id')).sudo().write(
                    {'order_follow_id': False}
                )
            self._sync_lot_follow()
        if follower_changed:
            self._sync_follower_users()
        return res

    def _sync_follower_users(self):
        for rec in self:
            rec.user_ids = rec.follower_id.member_ids

    def _sync_lot_follow(self):
        """Keep the reverse link stock.lot.order_follow_id in sync."""
        for rec in self:
            if rec.lot_serial_id:
                lot = rec.lot_serial_id.sudo()
                if lot.order_follow_id != rec:
                    lot.order_follow_id = rec.id

    def _creation_subtype(self):
        return self.env.ref('order_follow.mt_order_new')

    def _track_subtype(self, init_values):
        self.ensure_one()
        if 'status' in init_values:
            return self.env.ref('order_follow.mt_order_stage')
        return super()._track_subtype(init_values)

    def copy(self, default=None):
        self.ensure_one()
        if default is None:
            default = {}
        if "name" not in default:
            default["name"] = self._prepare_number(default)
        return super().copy(default)

    def action_duplicate(self):
        active_ids = self.env.context.get('active_ids', self.ids)
        for order in self.browse(active_ids):
            order.copy()

    def _prepare_number(self, values):
        seq = self.env["ir.sequence"]
        if "company_id" in values:
            seq = seq.with_company(values["company_id"])
        return seq.next_by_code("order.follow") or "/"

    # Actions
    STATUS_TRANSITIONS = {
        'new': ['under', 'cancel'],
        'under': ['on_way', 'cancel'],
        'on_way': ['entrepot', 'cancel'],
        'entrepot': ['transfer', 'customs', 'cancel'],
        'transfer': ['customs', 'cancel'],
        'customs': ['service', 'cancel'],
        'service': ['done', 'cancel'],
        'done': ['new', 'cancel'],
        'cancel': ['new'],
    }

    def _set_status(self, new_status):
        selection = dict(self._fields['status'].selection)
        for rec in self:
            if new_status not in self.STATUS_TRANSITIONS.get(rec.status, []):
                raise ValidationError(_(
                    "Invalid status transition: %(src)s -> %(dst)s"
                ) % {
                    'src': selection.get(rec.status, rec.status),
                    'dst': selection.get(new_status, new_status),
                })
        self.write({'status': new_status})

    def action_new(self):
        self._set_status('new')

    def action_under(self):
        self._set_status('under')

    def action_on_way(self):
        for rec in self:
            if not rec.lot_serial_id:
                raise ValidationError(_("Error: Product Serial No is missing."))
        self._set_status('on_way')

    def action_entrepot(self):
        self._set_status('entrepot')

    def action_transfer(self):
        self._set_status('transfer')

    def action_customs(self):
        self._set_status('customs')

    def action_service(self):
        self._set_status('service')

    def action_done(self):
        self._set_status('done')

    def action_cancel(self):
        self._set_status('cancel')
