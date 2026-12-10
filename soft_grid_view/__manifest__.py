{
    "name": "Soft Grid View",
    "version": "19.0.1.0.0",
    "category": "Technical/Views",
    "summary": "Editable 2D grid view for Odoo Community",
    "description": """
Soft Grid View
==============

An editable matrix (grid) view for Odoo Community Edition.

Rows are grouped by one or more record fields, columns are either a period of
time (day, week, month, year) built from a date field or the distinct values of
any other field, and the cells show an aggregated measure.

Usage::

    <grid string="Hours" editable="1">
        <field name="partner_id" type="row"/>
        <field name="date" type="col">
            <range name="week" string="Week" span="week" step="day" default="1"/>
            <range name="month" string="Month" span="month" step="day"/>
        </field>
        <field name="hours" type="measure" widget="float_time"/>
    </grid>

The module is generic: no per model server code is required to display a grid.
Writing a cell calls ``grid_update_cell(domain, measure_field_name, diff)``,
whose default implementation adds the difference to the matching records and
which can be overridden by any model needing a different behaviour.
    """,
    "author": "Softteknik Bilisim",
    "website": "https://softteknik.com",
    "license": "LGPL-3",
    "depends": ["web"],
    "data": [
        "security/ir.model.access.csv",
        "views/soft_grid_demo_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "soft_grid_view/static/src/js/**/*",
            "soft_grid_view/static/src/scss/grid_view.scss",
        ],
    },
    "installable": True,
    "application": False,
    "auto_install": False,
}
