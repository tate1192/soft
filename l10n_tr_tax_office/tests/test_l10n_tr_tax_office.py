"""Tests for the Turkish tax office (GİB) list module."""

from psycopg2 import IntegrityError

from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, tagged
from odoo.tools import mute_logger


@tagged("post_install", "-at_install")
class TestL10nTrTaxOffice(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.office_model = cls.env["l10n_tr.tax.office"]
        cls.istanbul = cls.env.ref("base.state_tr_34")
        cls.maslak = cls.office_model.search(
            [
                ("name", "=", "Maslak Vergi Dairesi Müdürlüğü"),
                ("state_id", "=", cls.istanbul.id),
            ],
            limit=1,
        )

    def test_01_list_is_loaded(self):
        self.assertGreaterEqual(self.office_model.search_count([]), 1000)
        self.assertTrue(self.maslak, "the shipped tax office list is missing Maslak")

    def test_02_office_fields(self):
        self.assertEqual(self.maslak.code, 34247)
        self.assertEqual(self.maslak.state_id, self.istanbul)
        self.assertEqual(self.maslak.state_code, "34")

    def test_03_code_is_unique_per_province(self):
        with (
            self.assertRaises(IntegrityError),
            mute_logger("odoo.sql_db"),
            self.cr.savepoint(),
        ):
            self.office_model.create(
                {
                    "name": "Duplicate Tax Office",
                    "code": self.maslak.code,
                    "state_id": self.istanbul.id,
                }
            )

    def test_04_partner_carries_the_tax_office(self):
        partner = self.env["res.partner"].create(
            {
                "name": "Tax Office Customer",
                "l10n_tr_tax_office_id": self.maslak.id,
            }
        )
        self.assertEqual(partner.l10n_tr_tax_office_id, self.maslak)

    def test_05_company_tax_office_lives_on_the_partner(self):
        company = self.env.company
        company.l10n_tr_tax_office_id = self.maslak
        self.assertEqual(company.partner_id.l10n_tr_tax_office_id, self.maslak)
        company.partner_id.l10n_tr_tax_office_id = False
        self.assertFalse(company.l10n_tr_tax_office_id)

    def test_06_partner_and_company_forms_show_the_field(self):
        partner_arch = self.env["res.partner"].get_view(view_type="form")["arch"]
        company_arch = self.env["res.company"].get_view(view_type="form")["arch"]
        self.assertIn("l10n_tr_tax_office_id", partner_arch)
        self.assertIn("l10n_tr_tax_office_id", company_arch)

    def test_07_search_by_name_and_province(self):
        found_ids = [item[0] for item in self.office_model.name_search("Maslak")]
        self.assertIn(self.maslak.id, found_ids)
        offices = self.office_model.search([("state_id", "=", self.istanbul.id)])
        self.assertTrue(offices)
        self.assertTrue(all(office.state_id == self.istanbul for office in offices))

    def test_08_plain_user_reads_but_cannot_edit(self):
        user = self.env["res.users"].create(
            {
                "name": "Office Reader",
                "login": "office_reader",
                "group_ids": [(6, 0, [self.env.ref("base.group_user").id])],
            }
        )
        self.assertGreater(self.office_model.with_user(user).search_count([]), 0)
        with self.assertRaises(AccessError), mute_logger("odoo.http"):
            self.office_model.with_user(user).create(
                {
                    "name": "Not Allowed",
                    "code": 99999,
                    "state_id": self.istanbul.id,
                }
            )
