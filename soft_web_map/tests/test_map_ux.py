from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestSoftWebMapUx(TransactionCase):
    def test_zoom_attributes_are_accepted(self):
        """The Relax NG schema accepts the new zoom attributes."""
        view = self.env["ir.ui.view"].create(
            {
                "name": "soft_web_map ux view",
                "model": "res.partner",
                "type": "leaflet_map",
                "arch": '<leaflet_map select_zoom="12" fit_max_zoom="10"/>',
            }
        )
        self.assertEqual(view.type, "leaflet_map")
        view.unlink()

    def test_unknown_attribute_is_still_rejected(self):
        """Relaxing the schema did not turn off validation."""
        with self.assertRaises(ValidationError):
            self.env["ir.ui.view"].create(
                {
                    "name": "soft_web_map bogus view",
                    "model": "res.partner",
                    "type": "leaflet_map",
                    "arch": '<leaflet_map bogus="1"/>',
                }
            )
