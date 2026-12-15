# Soft Grid View

Editable matrix (grid) view for **Odoo 19 Community**.

Rows are grouped by one or more fields of the model, columns are either a
navigable period built from a date field (day / week / month / year) or the
distinct values of any other field, and the cells show an aggregated measure.
Cells are editable when the architecture allows it.

The module is generic: displaying a grid on a model needs **no server side
code**. The server builds the whole matrix with a single `read_group` call and
writes a cell back through an overridable method.

## Installation

Add `soft_grid_view` to your addons path, update the app list and install
*Soft Grid View* (Technical/Views).

## Architecture

```xml
<grid string="Hours" editable="1">
    <field name="partner_id" type="row"/>
    <field name="date" type="col">
        <range name="week" string="Week" span="week" step="day" default="1"/>
        <range name="month" string="Month" span="month" step="day"/>
        <range name="year" string="Year" span="year" step="month"/>
    </field>
    <field name="hours" type="measure" widget="float_time"/>
    <field name="planned_hours" type="readonly"/>
</grid>
```

The view can also be declared with the `row_field`, `col_field` and
`value_field` attributes of the community implementations:

```xml
<grid row_field="partner_id" col_field="date" value_field="hours" editable="1">
    <field name="partner_id"/>
    <field name="date"/>
    <field name="hours"/>
</grid>
```

### Elements

| Element | Description |
| --- | --- |
| `field type="row"` | Grouping field(s) of the rows. At least one is required. Search view *Group By* filters are appended to these fields. Date fields cannot be used as rows. |
| `field type="col"` | Field displayed as columns. A `date` / `datetime` field produces a navigable period, any other `many2one`, `many2many`, `selection`, `char` or `boolean` field produces one column per value found in the domain. |
| `range` | Periods offered in the toolbar for a date column: `name`, `string`, `span` (day/week/month/year), `step` (day/week/month/year) and `default="1"`. |
| `field type="measure"` | Numeric field aggregated in the cells (integer, float or monetary). `widget="float_time"` displays and parses durations (`01:30`). |
| `field type="readonly"` | Optional field aggregated next to the measure, displayed as secondary information in the cell. |

### Attributes of `<grid>`

| Attribute | Description |
| --- | --- |
| `string` | Title of the view. |
| `editable="1"` | Allow writing cells. |
| `hide_line_total="1"` | Hide the total column. |
| `hide_column_total="1"` | Hide the total row. |

## Writing a cell

When the user types a value in a cell, the client sends the difference between
the new value and the aggregated value of the cell to:

```python
grid_update_cell(self, domain, measure_field_name, diff)
```

The default implementation, available on every model, adds the whole difference
to the **first** record matching the cell domain, so the aggregated value of the
cell stays correct when the cell contains several records, and raises a
`UserError` when the cell contains no record at all.

Models needing another behaviour (creating a line, splitting the difference,
applying business rules, ...) override it:

```python
class MyTimesheet(models.Model):
    _inherit = "my.timesheet"

    @api.model
    def grid_update_cell(self, domain, measure_field_name, diff):
        records = self.search(domain)
        if not records:
            records = self.create({...})
        records[0].write({measure_field_name: records[0][measure_field_name] + diff})
        return False
```

The method can also return an action (`dict`) to open on the client side.

## Server API

`soft_grid_read(domain, row_fields, col_field, measure_field, start, span, step, readonly_field)`
returns the matrix (`columns`, `rows`, `column_totals`, `grand_total`, `measure`,
`range`). Each column and each row carries the domain selecting its records;
each cell carries the domain of the cell.

## Limitations

* Do not install this module together with the Enterprise `web_grid` module:
  both register the same `grid` view type in the web client registry.
* Rows are not collapsible (sections are not implemented).
* `create_inline`, `display_empty` and `barchart_total` are accepted by the
  architecture but not implemented yet.
* The whole period is loaded at once. A single read returns at most
  `GRID_ROW_LIMIT` rows (500 by default, `row_limit` argument); the answer
  carries `truncated: true` and the client shows a notice when the matrix was
  cut. There is no pager.
* Aggregates are computed with `formatted_read_group`, so every field used by
  the grid (row, column, measure and readonly) must be stored and the measure
  field must carry a valid `aggregator`.
* Only the light theme is themed: Odoo 19 Community has no dark mode.

## Demo / reference model

The module ships a small reference model, `soft.grid.demo`, with two grids
available in *Settings > Technical > Grid Demo* (the menu is restricted to
`base.group_no_one`, i.e. debug mode): one with date columns
(day/week/month/year) and one with selection columns.

This model, its access rules and its views are loaded with the module (not as
demo data), because the automated tests need a concrete model to aggregate.
It has no business effect: no menu outside debug mode, no data.

## Tests

```bash
odoo-bin -d mydb -i soft_grid_view --test-enable --test-tags /soft_grid_view --stop-after-init
```

The suite covers the matrix construction, the date ranges and steps, the row and
column totals, the cell domains, the read only aggregate, the write path
(including multi record cells) and the view validation.
