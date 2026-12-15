# Copyright 2026 Softteknik Bilisim
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html).
"""Server side engine of the grid view.

The grid view is a pure client side view: the browser needs an aggregated
matrix (rows x columns) and, for every cell, the domain selecting the records
behind that cell.  This module builds the matrix with a single
``formatted_read_group`` call and writes a cell back through
``grid_update_cell``.
"""

from datetime import datetime, timedelta

import babel
import pytz
from babel.dates import format_date
from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import date_utils, get_lang

GRID_SPANS = ("day", "week", "month", "year")
GRID_STEPS = ("day", "week", "month", "year")
GRID_STEP_FORMAT = {
    "day": "EEE d",
    "week": "d MMM",
    "month": "MMM yyyy",
    "year": "yyyy",
}
SERVER_FMT = {"date": "%Y-%m-%d", "datetime": "%Y-%m-%d %H:%M:%S"}
NUMERIC_TYPES = ("integer", "float", "monetary")
COLUMN_TYPES = ("many2one", "many2many", "selection", "char", "boolean")
# Hard cap on the number of rows returned by a single read: a grid is loaded as
# a whole, so a high cardinality row field (20k partners) would freeze the
# browser.  The client is told when the matrix is truncated.
GRID_ROW_LIMIT = 500


def _grid_add(day, step, count=1):
    """Add ``count`` units of ``step`` to the date ``day``."""
    if step == "day":
        return day + timedelta(days=count)
    if step == "week":
        return day + timedelta(days=7 * count)
    if step == "month":
        return day + relativedelta(months=count)
    return day + relativedelta(years=count)


def _grid_start_of_period(day, span, week_start=0):
    """Return the first day of the ``span`` period containing ``day``.

    ``week_start`` uses the weekday numbering of :meth:`datetime.date.weekday`
    (0 = Monday) and follows the language of the environment, like the
    ``week`` granularity of ``formatted_read_group``.
    """
    if span == "week":
        return day - timedelta(days=(day.weekday() - week_start) % 7)
    if span == "month":
        return day.replace(day=1)
    if span == "year":
        return day.replace(month=1, day=1)
    return day


def _grid_parse_temporal(field, value):
    """Parse a server side date/datetime string according to ``field.type``."""
    if field.type == "datetime":
        return fields.Datetime.to_datetime(value)
    return fields.Date.to_date(value)


def _grid_value(env, field, raw):
    """Return ``(key, label)`` for a value returned by a formatted read_group."""
    if field.type in ("many2one", "many2many", "date", "datetime"):
        if not raw:
            return False, _("None")
        return raw[0], raw[1]
    if field.type == "selection":
        if not raw:
            return False, _("None")
        return raw, dict(field._description_selection(env)).get(raw, raw)
    if field.type == "boolean":
        return bool(raw), _("Yes") if raw else _("No")
    if raw in (False, None, ""):
        return False, _("None")
    return raw, str(raw)


def _grid_leaf(field, key):
    """Return the domain leaf selecting the given key for ``field``."""
    if field.type == "many2one":
        return [(field.name, "=", key or False)]
    if field.type == "many2many":
        return [(field.name, "in", [key])] if key else [(field.name, "not any", [])]
    return [(field.name, "=", key if key is not False else False)]


def _grid_key(value):
    """Return the client side key of a column value.

    The web client reads a cell with ``row.cells[column.key]``: the key must be
    the string produced by JavaScript's ``String(value)``, where booleans are
    lower case (``"true"``, ``"false"``), and not Python's ``str(True)`` or
    ``str(False)``.
    """
    if value is True:
        return "true"
    if value is False or value is None:
        return "false"
    return str(value)


def _grid_match_column(columns, field, raw):
    """Return the key of the column containing the group value ``raw``."""
    if not raw:
        return None
    value = raw[0]
    for column in columns:
        if column["start"] == value:
            return column["key"]
    # Fallback on bucket containment (misaligned week/month combinations).
    moment = _grid_parse_temporal(field, value)
    for column in columns:
        if (
            _grid_parse_temporal(field, column["start"])
            <= moment
            < _grid_parse_temporal(field, column["end"])
        ):
            return column["key"]
    return None


class Base(models.AbstractModel):
    """Add grid view support to every model, like the other view types."""

    _inherit = "base"

    # ------------------------------------------------------------------
    # Reading
    # ------------------------------------------------------------------
    @api.model
    def soft_grid_read(
        self,
        domain,
        row_fields,
        col_field,
        measure_field,
        start=None,
        span="week",
        step="day",
        readonly_field=None,
        row_limit=GRID_ROW_LIMIT,
    ):
        """Return the aggregated matrix displayed by the grid view.

        :param domain: search domain coming from the search view
        :param list row_fields: groupby specs used as rows (``field`` or
            ``field:granularity`` for non temporal fields)
        :param str col_field: field used as columns; a date/datetime field
            produces a navigable period, any other field produces one column
            per value found in the domain
        :param str measure_field: numeric field aggregated in the cells
        :param str start: first day of the displayed period (ISO date), defaults
            to the current period
        :param str span: displayed period, one of ``day``, ``week``, ``month``,
            ``year``
        :param str step: width of a column, one of ``day``, ``week``,
            ``month``, ``year``
        :param str readonly_field: optional field aggregated next to the
            measure and displayed as secondary information
        :param int row_limit: maximum number of rows returned (defaults to
            ``GRID_ROW_LIMIT``); the answer carries ``truncated`` when the
            matrix was cut
        """
        prepared = self._grid_prepare(
            row_fields, col_field, measure_field, readonly_field, span, step
        )
        start_day, columns, period_label, read_domain = self._grid_read_period(
            domain, prepared, start, span, step
        )
        if not row_limit or row_limit < 1:
            raise UserError(_("The grid row limit must be a positive number."))
        if not prepared["temporal"]:
            # Every row holds one group per distinct column value: the columns
            # must be known before the read so that the group limit below
            # covers ``row_limit + 1`` complete rows.
            col_groups = self.formatted_read_group(
                read_domain,
                [prepared["col_name"]],
                [],
            )
            columns = self._grid_value_columns(prepared["col_field"], col_groups)
        # Read one row more than allowed to detect a truncation.
        group_limit = (row_limit + 1) * max(len(columns), 1)
        groups = self.formatted_read_group(
            read_domain,
            prepared["groupby"],
            prepared["aggregates"],
            order=", ".join(prepared["groupby"]),
            limit=group_limit,
        )
        rows = self._grid_build_rows(prepared, columns, groups)
        truncated = len(rows) > row_limit
        if truncated:
            rows = dict(list(rows.items())[:row_limit])
        rows, column_totals, grand_total = self._grid_complete(rows, columns)
        return {
            "columns": columns,
            "rows": rows,
            "column_totals": column_totals,
            "grand_total": grand_total,
            "measure": self._grid_measure_info(prepared["measure"]),
            "range": {
                "start": start_day.strftime("%Y-%m-%d") if start_day else False,
                "span": span,
                "step": step,
                "label": period_label,
                "temporal": prepared["temporal"],
            },
            "empty": not groups,
            "truncated": truncated,
            "row_limit": row_limit,
        }

    def _grid_prepare(
        self, row_fields, col_field, measure_field, readonly_field, span, step
    ):
        """Validate the request and return the aggregation parameters."""
        row_specs = [spec for spec in (row_fields or []) if spec]
        if not row_specs:
            raise UserError(_("The grid view needs at least one field of type 'row'."))
        if not col_field:
            raise UserError(_("The grid view needs a field of type 'col'."))
        if not measure_field:
            raise UserError(_("The grid view needs a field of type 'measure'."))
        if span not in GRID_SPANS or step not in GRID_STEPS:
            raise UserError(_("Invalid grid range: span=%s, step=%s.", span, step))

        col_name = col_field.split(":")[0]
        row_specs = [spec for spec in row_specs if spec.split(":")[0] != col_name]
        if not row_specs:
            raise UserError(
                _("The grid view needs a row field different from its column field.")
            )

        for spec in row_specs + [col_field, measure_field, readonly_field or ""]:
            if not spec:
                continue
            field_name = spec.split(":")[0]
            if field_name not in self._fields:
                raise UserError(
                    _(
                        "Field %(field)s does not exist on model %(model)s.",
                        field=field_name,
                        model=self._name,
                    )
                )
            if not self._fields[field_name].store:
                raise UserError(
                    _(
                        "Field %(field)s of model %(model)s is not stored and "
                        "cannot be used in a grid view.",
                        field=field_name,
                        model=self._name,
                    )
                )

        for spec in row_specs:
            row_field = self._fields[spec.split(":")[0]]
            if row_field.type in ("date", "datetime"):
                raise UserError(
                    _(
                        "The field %s cannot be used as a row field: only date and "
                        "datetime fields can be used as column fields.",
                        row_field.name,
                    )
                )

        col_obj = self._fields[col_name]
        is_temporal = col_obj.type in ("date", "datetime")
        if not is_temporal and col_obj.type not in COLUMN_TYPES:
            raise UserError(
                _(
                    "The field %s cannot be used as a column field: use a date, "
                    "datetime, many2one, many2many, selection, char or boolean "
                    "field.",
                    col_name,
                )
            )

        measure = self._fields[measure_field]
        if measure.type not in NUMERIC_TYPES:
            raise UserError(
                _("The measure field %s must be a numeric field.", measure_field)
            )
        measure_spec = f"{measure_field}:{measure.aggregator or 'sum'}"
        aggregates = [measure_spec, "__count"]
        readonly_spec = None
        if readonly_field:
            readonly_obj = self._fields[readonly_field]
            if readonly_obj.type not in NUMERIC_TYPES:
                raise UserError(
                    _("The readonly field %s must be a numeric field.", readonly_field)
                )
            readonly_spec = f"{readonly_field}:{readonly_obj.aggregator or 'sum'}"
            aggregates.append(readonly_spec)

        return {
            "row_specs": row_specs,
            "col_name": col_name,
            "col_field": col_obj,
            "temporal": is_temporal,
            "measure": measure,
            "measure_spec": measure_spec,
            "readonly_spec": readonly_spec,
            "aggregates": aggregates,
            "groupby": row_specs + [f"{col_name}:{step}" if is_temporal else col_name],
        }

    def _grid_week_start(self):
        """Return the first day of week of the language (0 = Monday)."""
        return int(get_lang(self.env).week_start) - 1

    def _grid_server_bound(self, field, day):
        """Return ``day`` as the server value of ``field`` (UTC datetimes).

        A datetime day boundary is converted from the user's timezone to UTC,
        like the domains built by ``formatted_read_group``.  An unknown
        timezone falls back to UTC instead of raising.
        """
        if field.type != "datetime":
            return day.strftime(SERVER_FMT["date"])
        tz_name = self.env.context.get("tz")
        tz = pytz.timezone(tz_name) if tz_name in pytz.all_timezones_set else pytz.UTC
        local = tz.localize(datetime.combine(day, datetime.min.time()))
        return local.astimezone(pytz.utc).strftime(SERVER_FMT["datetime"])

    def _grid_read_period(self, domain, prepared, start, span, step):
        """Return the displayed period, its columns and the restricted domain."""
        read_domain = list(domain or [])
        if not prepared["temporal"]:
            return False, [], "", read_domain
        start_day = (
            fields.Date.to_date(start) if start else fields.Date.context_today(self)
        )
        start_day = _grid_start_of_period(start_day, span, self._grid_week_start())
        period_end = _grid_add(start_day, span)
        columns = self._grid_columns(prepared["col_field"], start_day, span, step)
        read_domain += [
            (
                prepared["col_name"],
                ">=",
                self._grid_server_bound(prepared["col_field"], start_day),
            ),
            (
                prepared["col_name"],
                "<",
                self._grid_server_bound(prepared["col_field"], period_end),
            ),
        ]
        return start_day, columns, self._grid_period_label(start_day, span), read_domain

    def _grid_build_rows(self, prepared, columns, groups):
        """Group the read_group result into rows of cells."""
        rows = {}
        for group in groups:
            keys, labels, row_domain = [], [], []
            for spec in prepared["row_specs"]:
                row_field = self._fields[spec.split(":")[0]]
                key, label = _grid_value(self.env, row_field, group[spec])
                keys.append(str(key))
                labels.append(label)
                row_domain += _grid_leaf(row_field, key)
            row_key = "|".join(keys)
            row = rows.setdefault(
                row_key,
                {
                    "key": row_key,
                    "label": " / ".join(labels),
                    "domain": row_domain,
                    "cells": {},
                    "total": 0.0,
                },
            )
            column = self._grid_group_column(prepared, columns, group)
            if column is None:
                continue
            cell = row["cells"].setdefault(
                str(column["key"]),
                {"value": 0.0, "count": 0, "domain": row_domain + column["domain"]},
            )
            value = group.get(prepared["measure_spec"]) or 0.0
            cell["value"] = value
            cell["count"] = group.get("__count") or 0
            if prepared["readonly_spec"]:
                cell["readonly"] = group.get(prepared["readonly_spec"])
            row["total"] += value
        return rows

    def _grid_group_column(self, prepared, columns, group):
        """Return the column a read_group row belongs to."""
        if prepared["temporal"]:
            key = _grid_match_column(
                columns, prepared["col_field"], group[prepared["groupby"][-1]]
            )
        else:
            key = _grid_key(
                _grid_value(
                    self.env, prepared["col_field"], group[prepared["col_name"]]
                )[0]
            )
        return next((column for column in columns if column["key"] == key), None)

    def _grid_complete(self, rows, columns):
        """Add the missing cells and compute the row and column totals."""
        column_totals = {str(column["key"]): 0.0 for column in columns}
        grand_total = 0.0
        for row in rows.values():
            for column in columns:
                key = str(column["key"])
                if key not in row["cells"]:
                    row["cells"][key] = {
                        "value": 0.0,
                        "count": 0,
                        "domain": row["domain"] + column["domain"],
                    }
                column_totals[key] += row["cells"][key]["value"]
            grand_total += row["total"]
        return list(rows.values()), column_totals, grand_total

    def _grid_measure_info(self, measure):
        """Return the description of the measure used to format the cells."""
        # ``get_digits`` only exists on Float/Monetary: an Integer measure
        # (``color``, ``id``, ...) would raise AttributeError.
        digits = (
            measure.get_digits(self.env) if hasattr(measure, "get_digits") else None
        )
        digits = digits or (16, 0 if measure.type == "integer" else 2)
        return {
            "name": measure.name,
            "type": measure.type,
            "digits": digits[1],
            "currency_id": (
                self.env.company.currency_id.id if measure.type == "monetary" else False
            ),
        }

    def _grid_columns(self, field, start_day, span, step):
        """Return the column descriptions of the period starting at ``start_day``."""
        period_end = _grid_add(start_day, span)
        cursor = start_day
        if step == "week":
            # Week buckets follow the ``week`` granularity of
            # ``formatted_read_group``: they start on the first day of week of
            # the language, which can be before the first day of the period.
            cursor = _grid_start_of_period(start_day, "week", self._grid_week_start())
        locale = get_lang(self.env).code
        today = fields.Date.context_today(self)

        columns = []
        while cursor < period_end:
            bucket_end = _grid_add(cursor, step)
            start_str = self._grid_server_bound(field, cursor)
            end_str = self._grid_server_bound(field, bucket_end)
            # The column domain is clipped to the displayed period: a partial
            # week must not select records outside of it when a cell is written.
            domain_start = self._grid_server_bound(
                field, max(cursor, start_day)
            )
            domain_end = self._grid_server_bound(field, min(bucket_end, period_end))
            columns.append(
                {
                    "key": start_str,
                    "label": format_date(
                        cursor, format=GRID_STEP_FORMAT[step], locale=locale
                    ),
                    "start": start_str,
                    "end": end_str,
                    "is_today": cursor <= today < bucket_end,
                    "is_weekend": step == "day" and cursor.weekday() >= 5,
                    "domain": [
                        (field.name, ">=", domain_start),
                        (field.name, "<", domain_end),
                    ],
                }
            )
            cursor = bucket_end
        return columns

    def _grid_value_columns(self, field, groups):
        """Return one column per distinct value found in ``groups``."""
        columns = []
        seen = set()
        for group in groups:
            raw_key, label = _grid_value(self.env, field, group[field.name])
            key = _grid_key(raw_key)
            if key in seen:
                continue
            seen.add(key)
            columns.append(
                {
                    "key": key,
                    "label": label,
                    "start": False,
                    "end": False,
                    "is_today": False,
                    "is_weekend": False,
                    "domain": _grid_leaf(field, raw_key),
                }
            )
        return columns

    def _grid_period_label(self, start_day, span):
        locale = get_lang(self.env).code
        if span == "week":
            year, week = date_utils.weeknumber(
                babel.Locale.parse(locale), start_day
            )
            return f"W{week:02d} {year}"
        if span == "month":
            return format_date(start_day, format="MMMM yyyy", locale=locale)
        if span == "day":
            return format_date(start_day, format="d MMMM yyyy", locale=locale)
        return str(start_day.year)

    # ------------------------------------------------------------------
    # Writing
    # ------------------------------------------------------------------
    @api.model
    def grid_update_cell(self, domain, measure_field_name, diff):
        """Add ``diff`` to the measure of the records matching ``domain``.

        This default implementation adds the whole difference to the first
        matching record, so that the aggregated value of the cell stays
        consistent when the cell contains several records.  Models needing a
        finer behaviour (creating a line, splitting the difference, ...) must
        override this method.

        :param list domain: domain selecting the records of the cell
        :param str measure_field_name: name of the aggregated measure field
        :param float diff: value to add to the cell
        :return: ``False``, or an action to open on the client side
        """
        measure = self._fields.get(measure_field_name)
        if measure is None:
            raise UserError(
                _(
                    "Field %s does not exist on model %s.",
                    measure_field_name,
                    self._name,
                )
            )
        if measure.type not in NUMERIC_TYPES:
            raise UserError(
                _(
                    "The measure field %s is not a numeric field and cannot be "
                    "written from a grid view.",
                    measure_field_name,
                )
            )
        records = self.search(domain, limit=1)
        if not records:
            raise UserError(
                _(
                    "This cell does not contain any record of %(model)s yet. "
                    "Override 'grid_update_cell' on the model to define how a new "
                    "record must be created.",
                    model=self._name,
                )
            )
        record = records[0]
        record.write(
            {measure_field_name: (record[measure_field_name] or 0.0) + (diff or 0.0)}
        )
        return False
