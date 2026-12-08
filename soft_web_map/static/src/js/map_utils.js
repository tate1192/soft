/** @odoo-module **/

/**
 * Pure helpers shared by the map model and renderer.
 *
 * These functions deliberately have no OWL or Leaflet imports so they can be
 * unit tested without mounting a component or loading the Leaflet bundle.
 */

/**
 * Convert a value coming from ``search_read`` into a finite coordinate.
 *
 * Odoo returns ``False`` for an unset Float field, and ``Number(false)`` is
 * ``0``: treating that as a coordinate places markers at (0, lng) or (lat, 0).
 * Numeric strings are accepted for models that keep coordinates in Char
 * fields; booleans, arrays, objects and empty strings are rejected.
 *
 * @param {*} value
 * @returns {number|null} the coordinate, or null when unusable
 */
export function parseCoordinate(value) {
    if (typeof value !== "number" && typeof value !== "string") {
        return null;
    }
    if (typeof value === "string" && value.trim() === "") {
        return null;
    }
    const number = Number(value);
    return Number.isFinite(number) ? number : null;
}

/**
 * Return the coordinates of a record, or ``null`` when it has no usable
 * geolocation.
 *
 * @param {Object} record
 * @param {string} [latField]
 * @param {string} [lngField]
 * @returns {{lat: number, lng: number}|null}
 */
export function getCoordinates(
    record,
    latField = "partner_latitude",
    lngField = "partner_longitude"
) {
    if (!record) {
        return null;
    }
    const lat = parseCoordinate(record[latField]);
    const lng = parseCoordinate(record[lngField]);
    if (lat === null || lng === null) {
        return null;
    }
    if (lat < -90 || lat > 90 || lng < -180 || lng > 180) {
        return null;
    }
    // (0, 0) is the default value of the Odoo geolocation fields.
    if (lat === 0 && lng === 0) {
        return null;
    }
    return { lat, lng };
}

/**
 * Extend the search domain so the pager loads and counts located records
 * instead of the first ``limit`` rows of the action domain.
 *
 * Odoo 19 gives every field a "falsy value" (0 for Float/Integer/Monetary,
 * '' for Char/Text), and ``False`` in a domain is compared against it:
 *
 *  - ``('float_field', '!=', False)`` becomes ``NOT IN (0)``, NOT
 *    ``IS NOT NULL``. On a Float it excludes both 0 and NULL rows, because
 *    ``NULL NOT IN (0)`` is NULL. Using it for both coordinates collapses the
 *    domain to ``lat != 0 AND lng != 0`` and silently hides records with a
 *    single zero coordinate such as (0, 29) or (41, 0) (issue #87).
 *  - ``('char_field', '!=', False)`` becomes ``NOT IN ('')``: a real null
 *    check that keeps ``'0'`` values.
 *  - ``('field', '!=', 0)`` excludes the zero/falsy value (and NULL on
 *    numeric fields). ``["|", lat != 0, lng != 0]`` is therefore exactly
 *    ``! (lat = 0 AND lng = 0)``: it drops Odoo's (0, 0) "unlocated" default
 *    while keeping single-zero coordinates, matching ``getCoordinates()``.
 *
 * A plain list of leaves is implicitly ANDed by Odoo, so appending these
 * leaves combines them with the user's domain. For text coordinate fields we
 * additionally exclude empty/NULL values on either axis.
 *
 * Known Odoo 19 limitation: on numeric fields 0 and NULL share the same
 * falsy value, so a record with only one axis set (e.g. lat=39.9, lng=NULL)
 * can still be returned and consume a ``limit`` slot. ``getCoordinates()``
 * remains the final authority and drops it.
 *
 * The filter is skipped when a coordinate field is not stored or not
 * searchable (for example a non-stored computed field), or has a type we
 * cannot reason about, because searching on such a field raises on the
 * server or could silently hide records. The renderer still drops records
 * without usable coordinates in that case.
 *
 * @param {Array} domain the user's search domain
 * @param {string} latField
 * @param {string} lngField
 * @param {Object} [fields] model field metadata delivered with ``get_views``
 * @returns {Array} the domain to use for ``search_read`` and ``search_count``
 */
export function buildLocatedDomain(domain, latField, lngField, fields = {}) {
    const TEXT_TYPES = ["char", "text"];
    const NUMERIC_TYPES = ["float", "integer", "monetary"];
    const FILTERABLE_TYPES = [...TEXT_TYPES, ...NUMERIC_TYPES];
    const isFilterable = (name) => {
        const field = fields[name];
        return (
            Boolean(field) &&
            field.store === true &&
            field.searchable !== false &&
            FILTERABLE_TYPES.includes(field.type)
        );
    };
    if (!isFilterable(latField) || !isFilterable(lngField)) {
        return domain;
    }
    // On text fields "!= False" is a null check (NOT IN ('')). On numeric
    // fields it would mean "!= 0" and hide single-zero coordinates, so add
    // these leaves only for text fields.
    const nullLeaves = [latField, lngField]
        .filter((name) => TEXT_TYPES.includes(fields[name].type))
        .map((name) => [name, "!=", false]);
    return [
        ...domain,
        ...nullLeaves,
        "|",
        [latField, "!=", 0],
        [lngField, "!=", 0],
    ];
}
