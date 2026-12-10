# Copyright 2026 Softteknik Bilisim
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html).

from odoo import fields, models


class IrUiView(models.Model):
    _inherit = "ir.ui.view"

    type = fields.Selection(selection_add=[("grid", "Grid")])

    def _get_view_info(self):
        """Declare the grid view in the view switcher of the web client."""
        return {"grid": {"icon": "fa fa-th"}} | super()._get_view_info()

    def unlink(self):
        """Keep actions consistent when the last grid view of a model is removed."""
        grid_views = self.filtered(lambda view: view.type == "grid")
        if grid_views:
            self.env["ir.actions.act_window.view"].search(
                [("view_mode", "=", "grid"), ("view_id", "in", grid_views.ids)],
            ).unlink()
        result = super().unlink()
        if grid_views:
            models_with_grid = set(
                self.search([("type", "=", "grid")]).mapped("model"),
            )
            for action in self.env["ir.actions.act_window"].search(
                [("view_mode", "like", "grid")],
            ):
                if action.res_model not in models_with_grid:
                    action.view_mode = ",".join(
                        mode for mode in action.view_mode.split(",") if mode != "grid"
                    )
        return result


class IrActionsActWindowView(models.Model):
    _inherit = "ir.actions.act_window.view"

    view_mode = fields.Selection(
        selection_add=[("grid", "Grid")],
        ondelete={"grid": "cascade"},
    )
