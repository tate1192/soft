from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged

from odoo.addons.soft_web_map.hooks import uninstall_hook


@tagged("post_install", "-at_install")
class TestSoftWebMap(TransactionCase):
    def test_default_view_for_model_without_stored_view(self):
        """A model without a leaflet_map view gets the fallback architecture."""
        result = self.env["res.users"].get_view(view_type="leaflet_map")
        self.assertIn("<leaflet_map", result["arch"])
        self.assertIn('string="User"', result["arch"])

    def test_valid_view_arch_is_accepted(self):
        view = self.env["ir.ui.view"].create(
            {
                "name": "soft_web_map test view",
                "model": "res.partner",
                "type": "leaflet_map",
                "arch": (
                    '<leaflet_map latitude="partner_latitude" '
                    'longitude="partner_longitude">'
                    '<field name="display_name"/>'
                    "</leaflet_map>"
                ),
            }
        )
        self.assertEqual(view.type, "leaflet_map")
        view.unlink()

    def test_invalid_view_arch_is_rejected(self):
        with self.assertRaises(ValidationError):
            self.env["ir.ui.view"].create(
                {
                    "name": "soft_web_map invalid view",
                    "model": "res.partner",
                    "type": "leaflet_map",
                    "arch": "<leaflet_map><bogus/></leaflet_map>",
                }
            )

    def test_extended_arch_is_accepted(self):
        """The Relax NG schema still accepts the documented options block."""
        view = self.env["ir.ui.view"].create(
            {
                "name": "soft_web_map extended view",
                "model": "res.partner",
                "type": "leaflet_map",
                "arch": (
                    '<leaflet_map latitude="partner_latitude" '
                    'longitude="partner_longitude" limit="80" zoom="6" '
                    'clustering="1" clustering_radius="80" hide_address="0" '
                    'map_height="500px" default_order="name asc">'
                    '<field name="display_name"/>'
                    "<options>"
                    '<tile_layer url="https://tiles.example/{z}/{x}/{y}.png"/>'
                    '<clustering enabled="1" radius="80"/>'
                    "</options>"
                    "</leaflet_map>"
                ),
            }
        )
        self.assertEqual(view.type, "leaflet_map")
        view.unlink()

    def test_leaflet_map_type_and_mode_are_registered(self):
        """Both selections and the view switcher metadata expose the view."""
        view_types = self.env["ir.ui.view"].fields_get(["type"])["type"]["selection"]
        self.assertIn("leaflet_map", [code for code, _label in view_types])
        view_modes = self.env["ir.actions.act_window.view"].fields_get(["view_mode"])[
            "view_mode"
        ]["selection"]
        self.assertIn("leaflet_map", [code for code, _label in view_modes])
        self.assertIn("leaflet_map", self.env["ir.ui.view"].get_view_info())

    def test_located_domain_keeps_single_zero_coordinates(self):
        """Regression for issue #87: the SQL domain must match getCoordinates().

        On a Float, Odoo 19's falsy value is 0, so ``('field', '!=', False)``
        becomes ``NOT IN (0)`` (it also drops NULL rows). Applying it to both
        axes collapses the filter to ``lat != 0 AND lng != 0`` and hides
        records with a single zero coordinate. ``buildLocatedDomain()``
        therefore emits only the ``|`` (lat != 0 OR lng != 0) clause for
        numeric fields.
        """
        Partner = self.env["res.partner"]
        located = Partner.create(
            {
                "name": "swm located",
                "partner_latitude": 39.9334,
                "partner_longitude": 32.8597,
            }
        )
        zero_lat = Partner.create(
            {"name": "swm zero lat", "partner_latitude": 0, "partner_longitude": 29.0}
        )
        zero_lng = Partner.create(
            {"name": "swm zero lng", "partner_latitude": 41.0, "partner_longitude": 0}
        )
        zero_both = Partner.create(
            {"name": "swm zero both", "partner_latitude": 0, "partner_longitude": 0}
        )
        null_both = Partner.create({"name": "swm null both"})
        ids = (located + zero_lat + zero_lng + zero_both + null_both).ids

        # ``!= False`` is NOT a null check on a Float field.
        not_false = Partner.search(
            [["id", "in", ids], ["partner_latitude", "!=", False]]
        )
        not_zero = Partner.search([["id", "in", ids], ["partner_latitude", "!=", 0]])
        self.assertEqual(sorted(not_false.ids), sorted(not_zero.ids))

        # The domain emitted by buildLocatedDomain() for numeric fields.
        domain = [
            ["id", "in", ids],
            "|",
            ["partner_latitude", "!=", 0],
            ["partner_longitude", "!=", 0],
        ]
        found = Partner.search(domain)
        self.assertIn(located, found)
        self.assertIn(zero_lat, found)
        self.assertIn(zero_lng, found)
        self.assertNotIn(zero_both, found)
        self.assertNotIn(null_both, found)

    def test_char_falsy_value_is_empty_string(self):
        """On Char fields ``!= False`` is ``!= ''`` and keeps ``'0'`` values."""
        Partner = self.env["res.partner"]
        empty = Partner.create({"name": "swm char empty", "street": ""})
        zero = Partner.create({"name": "swm char zero", "street": "0"})
        null = Partner.create({"name": "swm char null", "street": False})
        value = Partner.create({"name": "swm char value", "street": "Ankara"})
        ids = (empty + zero + null + value).ids

        found = Partner.search([["id", "in", ids], ["street", "!=", False]])
        self.assertIn(zero, found)
        self.assertIn(value, found)
        self.assertNotIn(empty, found)
        self.assertNotIn(null, found)

    def test_uninstall_hook_cleans_window_actions(self):
        Action = self.env["ir.actions.act_window"]
        only_map = Action.create(
            {
                "name": "soft_web_map only action",
                "res_model": "res.partner",
                "view_mode": "leaflet_map",
                "mobile_view_mode": "leaflet_map",
            }
        )
        mixed = Action.create(
            {
                "name": "soft_web_map mixed action",
                "res_model": "res.partner",
                "view_mode": "list,leaflet_map",
                "mobile_view_mode": "kanban,leaflet_map",
            }
        )
        mobile_only = Action.create(
            {
                "name": "soft_web_map mobile only action",
                "res_model": "res.partner",
                "view_mode": "list",
                "mobile_view_mode": "leaflet_map",
            }
        )

        uninstall_hook(self.env)

        self.assertFalse(only_map.exists())
        self.assertEqual(mixed.view_mode, "list")
        self.assertEqual(mixed.mobile_view_mode, "kanban")
        self.assertEqual(mobile_only.mobile_view_mode, "kanban")
