# Copyright 2026 Softteknik Bilisim
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html).
"""Validation of the grid view architecture."""

import functools
import logging

from lxml import etree

from odoo.tools import file_open, view_validation

_logger = logging.getLogger(__name__)


@functools.lru_cache(maxsize=1)
def _grid_validator():
    with file_open("soft_grid_view/views/grid.rng") as schema:
        return etree.RelaxNG(etree.parse(schema))


@view_validation.validate("grid")
def schema_grid(arch, **kwargs):
    """Check the grid view against its RelaxNG schema."""
    validator = _grid_validator()
    if validator.validate(arch):
        return True

    for error in validator.error_log:
        _logger.error("%s", error)
    return False


@view_validation.validate("grid")
def valid_field_types(arch, **kwargs):
    """A grid view needs exactly one col field, one measure field and one row field."""
    counts = {"col": 0, "measure": 0}
    rows = 0
    for node in arch.iterdescendants("field"):
        field_type = node.get("type")
        if field_type == "row":
            rows += 1
        elif field_type in counts:
            counts[field_type] += 1
        elif field_type == "readonly":
            continue
        elif field_type is not None:
            return False
    return rows >= 1 and counts["col"] == 1 and counts["measure"] == 1
