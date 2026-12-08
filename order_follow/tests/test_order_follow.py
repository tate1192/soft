from psycopg2 import IntegrityError

from odoo.exceptions import ValidationError
from odoo.tests import Form
from odoo.tests.common import TransactionCase, tagged
from odoo.tools import mute_logger


@tagged('post_install', '-at_install')
class TestOrderFollow(TransactionCase):

    def setUp(self):
        super().setUp()
        self.product = self.env['product.product'].create({'name': 'Machine'})
        self.lot = self.env['stock.lot'].create({
            'name': 'SN-001',
            'product_id': self.product.id,
        })

    def _create(self, **vals):
        vals.setdefault('subject', 'Test Order')
        return self.env['order.follow'].create(vals)

    def _create_team(self, members):
        return self.env['order.follow.user'].create({
            'name': 'Follow Team',
            'member_ids': [(6, 0, members.ids)],
        })

    def _create_follow_user(self):
        return self.env['res.users'].with_context(
            no_reset_password=True,
        ).create({
            'name': 'Follow Rule User',
            'login': 'follow_rule_user',
            'email': 'follow_rule_user@example.com',
            'company_id': self.env.company.id,
            'company_ids': [(6, 0, [self.env.company.id])],
            'group_ids': [(6, 0, [
                self.env.ref('base.group_user').id,
                self.env.ref('order_follow.group_user_follow').id,
            ])],
        })

    def test_name_from_sequence(self):
        order = self._create()
        self.assertNotEqual(order.name, 'New')
        self.assertTrue(order.name.startswith('OFS-'))

    def test_name_generated_when_false(self):
        order = self._create(name=False)
        self.assertTrue(order.name)
        self.assertTrue(order.name.startswith('OFS-'))

    def test_status_transitions_valid(self):
        order = self._create(lot_serial_id=self.lot.id)
        order.action_under()
        self.assertEqual(order.status, 'under')
        order.action_on_way()
        order.action_entrepot()
        order.action_transfer()
        self.assertEqual(order.status, 'transfer')
        order.action_customs()
        order.action_service()
        order.action_done()
        self.assertEqual(order.status, 'done')
        order.action_new()
        self.assertEqual(order.status, 'new')

    def test_status_transition_invalid(self):
        order = self._create()
        with self.assertRaises(ValidationError):
            order.action_customs()

    def test_on_way_requires_lot(self):
        order = self._create()
        order.action_under()
        with self.assertRaises(ValidationError):
            order.action_on_way()

    def test_cancel_from_any_active_state(self):
        order = self._create()
        order.action_cancel()
        self.assertEqual(order.status, 'cancel')
        order.action_new()
        self.assertEqual(order.status, 'new')

    def test_order_status_default(self):
        order = self._create()
        self.assertEqual(order.order_status, 'free')

    def test_status_tracking(self):
        order = self._create()
        self.env.cr.precommit.run()
        order.action_under()
        self.env.cr.precommit.run()
        order.invalidate_recordset()
        subtype = self.env.ref('order_follow.mt_order_stage')
        self.assertTrue(
            order.message_ids.filtered(
                lambda message: message.subtype_id == subtype
            )
        )

    def test_creation_subtype(self):
        order = self._create()
        subtype = self.env.ref('order_follow.mt_order_new')
        self.assertTrue(
            order.message_ids.filtered(
                lambda message: message.subtype_id == subtype
            )
        )

    def test_unique_lot(self):
        self._create(lot_serial_id=self.lot.id)
        with mute_logger('odoo.sql_db'), self.assertRaises(IntegrityError):
            self._create(lot_serial_id=self.lot.id)

    def test_lot_reverse_link(self):
        order = self._create(lot_serial_id=self.lot.id)
        self.lot.invalidate_recordset()
        self.assertEqual(self.lot.order_follow_id, order)

    def test_lot_product_mismatch(self):
        other_product = self.env['product.product'].create({
            'name': 'Other Machine',
        })
        other_lot = self.env['stock.lot'].create({
            'name': 'SN-002',
            'product_id': other_product.id,
        })
        with self.assertRaises(ValidationError):
            self._create(
                product_id=self.product.id,
                lot_serial_id=other_lot.id,
            )

    def test_lot_company_mismatch(self):
        company = self.env['res.company'].create({'name': 'Other Company'})
        product = self.env['product.product'].create({
            'name': 'Other Company Machine',
            'company_id': company.id,
        })
        lot = self.env['stock.lot'].create({
            'name': 'SN-OTHER',
            'product_id': product.id,
        })
        order = self._create()
        with self.assertRaises(ValidationError):
            lot.sudo().order_follow_id = order

    def test_onchange_follower_id(self):
        # uid 1 (env.user) is inactive, use an active user for the M2M
        admin = self.env.ref('base.user_admin')
        team = self._create_team(admin)
        form = Form(self.env['order.follow'])
        form.follower_id = team
        self.assertEqual(form.user_ids.ids, [admin.id])

    def test_follower_sync_on_create(self):
        admin = self.env.ref('base.user_admin')
        team = self._create_team(admin)
        order = self._create(follower_id=team.id)
        self.assertEqual(order.user_ids, team.member_ids)

    def test_follower_sync_on_write(self):
        admin = self.env.ref('base.user_admin')
        team_a = self._create_team(admin)
        team_b = self._create_team(admin)
        order = self._create(follower_id=team_a.id)
        order.follower_id = team_b
        self.assertEqual(order.user_ids, team_b.member_ids)
        order.follower_id = False
        self.assertFalse(order.user_ids)

    def test_follower_sync_preserves_manual_assignees(self):
        admin = self.env.ref('base.user_admin')
        team = self._create_team(admin)
        other_user = self._create_follow_user()
        order = self._create(
            follower_id=team.id,
            user_ids=[(6, 0, [other_user.id])],
        )
        self.assertEqual(order.user_ids, other_user)

    def test_personal_rule_allows_creator(self):
        user = self._create_follow_user()
        order = self._create(user_id=user.id)
        found = self.env['order.follow'].with_user(user).search([
            ('id', '=', order.id),
        ])
        self.assertEqual(found, order)

    def test_company_rule_hides_other_company_tags(self):
        company = self.env['res.company'].create({'name': 'Other Company'})
        other_tag = self.env['order.follow.tags'].create({
            'name': 'Other Company Tag',
            'company_id': company.id,
        })
        user = self._create_follow_user()
        visible_tags = self.env['order.follow.tags'].with_user(user).search([])
        self.assertNotIn(other_tag, visible_tags)

    def test_lot_link_cleared_on_change(self):
        order = self._create(lot_serial_id=self.lot.id)
        other_lot = self.env['stock.lot'].create({
            'name': 'SN-002',
            'product_id': self.product.id,
        })
        order.lot_serial_id = other_lot
        self.lot.invalidate_recordset()
        other_lot.invalidate_recordset()
        self.assertFalse(self.lot.order_follow_id)
        self.assertEqual(other_lot.order_follow_id, order)

    def test_lot_link_cleared_on_remove(self):
        order = self._create(lot_serial_id=self.lot.id)
        order.lot_serial_id = False
        self.lot.invalidate_recordset()
        self.assertFalse(self.lot.order_follow_id)
