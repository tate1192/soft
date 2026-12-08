from odoo.exceptions import ValidationError
from odoo.tests import Form, TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestOrderFollowSale(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env['res.partner'].create({'name': 'Customer'})
        cls.product = cls.env['product.product'].create({'name': 'Machine'})
        cls.sale = cls._create_sale(cls.partner)
        cls.sale_line = cls.sale.order_line[0]
        cls.follow = cls.env['order.follow'].create({
            'subject': 'Sale follow',
            'sale_id': cls.sale.id,
            'sale_line_id': cls.sale_line.id,
        })

    @classmethod
    def _create_sale(cls, partner=None):
        return cls.env['sale.order'].create({
            'partner_id': (partner or cls.partner).id,
            'order_line': [(0, 0, {
                'product_id': cls.product.id,
                'product_uom_qty': 1,
            })],
        })

    def _refresh(self, record):
        record.invalidate_recordset()
        return record

    def test_follow_count(self):
        self.assertEqual(self._refresh(self.sale).follow_count, 1)
        extra = self.env['order.follow'].create({
            'subject': 'Second follow',
            'sale_id': self.sale.id,
        })
        self.assertEqual(self._refresh(self.sale).follow_count, 2)
        extra.unlink()
        self.assertEqual(self._refresh(self.sale).follow_count, 1)

    def test_follow_count_multi_record(self):
        other_sale = self._create_sale()
        self.env['order.follow'].create({
            'subject': 'Other sale follow',
            'sale_id': other_sale.id,
        })
        orders = self.sale | other_sale
        orders.invalidate_recordset()
        self.assertEqual(orders.mapped('follow_count'), [1, 1])

    def test_order_follow_ids(self):
        self.assertIn(self.follow, self.sale.order_follow_ids)

    def test_sale_user_id_related(self):
        self.assertEqual(self.follow.sale_user_id, self.sale.user_id)

    def test_show_follow_action(self):
        action = self.sale.show_follow()
        self.assertEqual(action['res_model'], 'order.follow')
        self.assertEqual(action['domain'], [('sale_id', '=', self.sale.id)])
        self.assertEqual(action['context']['default_sale_id'], self.sale.id)
        self.assertEqual(
            action['context']['default_partner_id'], self.partner.id,
        )

    def test_onchange_sale(self):
        form = Form(self.env['order.follow'])
        form.sale_id = self.sale
        form.sale_line_id = self.sale_line
        self.assertEqual(form.partner_id, self.partner)
        self.assertEqual(form.sale_user_id, self.sale.user_id)
        self.assertEqual(form.sale_line_id, self.sale_line)

    def test_onchange_sale_clears_other_line(self):
        other_sale = self._create_sale()
        form = Form(self.env['order.follow'].browse(self.follow.id))
        form.sale_id = other_sale
        self.assertFalse(form.sale_line_id)

    def test_sale_line_must_belong_to_sale(self):
        other_sale = self._create_sale()
        other_line = other_sale.order_line[0]
        with self.assertRaises(ValidationError):
            self.env['order.follow'].create({
                'subject': 'Mismatched line',
                'sale_id': self.sale.id,
                'sale_line_id': other_line.id,
            })

    def test_partner_sync_on_create(self):
        follow = self.env['order.follow'].create({
            'subject': 'RPC follow',
            'sale_id': self.sale.id,
        })
        self.assertEqual(follow.partner_id, self.partner)

    def test_partner_sync_on_write(self):
        follow = self.env['order.follow'].create({'subject': 'RPC follow'})
        follow.sale_id = self.sale
        self.assertEqual(follow.partner_id, self.partner)

    def test_partner_sync_preserves_manual_partner(self):
        other_partner = self.env['res.partner'].create({'name': 'Other'})
        follow = self.env['order.follow'].create({
            'subject': 'Manual partner',
            'sale_id': self.sale.id,
            'partner_id': other_partner.id,
        })
        self.assertEqual(follow.partner_id, other_partner)
        follow.write({
            'sale_id': self.sale.id,
            'partner_id': other_partner.id,
        })
        self.assertEqual(follow.partner_id, other_partner)
