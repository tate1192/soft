/** @odoo-module **/

import { describe, expect, test } from "@odoo/hoot";

import {
    buildLocatedDomain,
    getCoordinates,
    parseCoordinate,
} from "@soft_web_map/js/map_utils";

describe("parseCoordinate", () => {
    test("Odoo's False for an unset Float is not a coordinate", () => {
        // Regression: Number(false) === 0 used to place markers at (0, lng).
        expect(parseCoordinate(false)).toBe(null);
        expect(parseCoordinate(null)).toBe(null);
        expect(parseCoordinate(undefined)).toBe(null);
    });

    test("empty, boolean and structured values are rejected", () => {
        expect(parseCoordinate("")).toBe(null);
        expect(parseCoordinate("   ")).toBe(null);
        expect(parseCoordinate(true)).toBe(null);
        expect(parseCoordinate([])).toBe(null);
        expect(parseCoordinate({})).toBe(null);
        expect(parseCoordinate("Ankara")).toBe(null);
    });

    test("numbers and numeric strings are accepted", () => {
        expect(parseCoordinate(39.9334)).toBe(39.9334);
        expect(parseCoordinate(0)).toBe(0);
        expect(parseCoordinate("32.8597")).toBe(32.8597);
    });
});

describe("getCoordinates", () => {
    test("returns the coordinates of a located record", () => {
        expect(
            getCoordinates({ partner_latitude: 39.9334, partner_longitude: 32.8597 })
        ).toEqual({ lat: 39.9334, lng: 32.8597 });
    });

    test("uses the configured coordinate fields", () => {
        expect(
            getCoordinates({ geo_lat: "41.0082", geo_lng: 28.9784 }, "geo_lat", "geo_lng")
        ).toEqual({ lat: 41.0082, lng: 28.9784 });
    });

    test("rejects a record with only one coordinate set", () => {
        // Regression: the missing axis became 0 and produced a bogus marker.
        expect(
            getCoordinates({ partner_latitude: 39.9334, partner_longitude: false })
        ).toBe(null);
        expect(
            getCoordinates({ partner_latitude: false, partner_longitude: 32.8597 })
        ).toBe(null);
    });

    test("rejects the Odoo (0, 0) default", () => {
        expect(getCoordinates({ partner_latitude: 0, partner_longitude: 0 })).toBe(null);
    });

    test("keeps single-zero coordinates (issue #87)", () => {
        // The SQL domain must not hide these either: see the
        // buildLocatedDomain tests below.
        expect(getCoordinates({ partner_latitude: 0, partner_longitude: 29 })).toEqual({
            lat: 0,
            lng: 29,
        });
        expect(getCoordinates({ partner_latitude: 41, partner_longitude: 0 })).toEqual({
            lat: 41,
            lng: 0,
        });
    });

    test("rejects out-of-range coordinates", () => {
        expect(
            getCoordinates({ partner_latitude: 91, partner_longitude: 32.8597 })
        ).toBe(null);
        expect(
            getCoordinates({ partner_latitude: 39.9334, partner_longitude: 181 })
        ).toBe(null);
    });

    test("rejects a missing record", () => {
        expect(getCoordinates(null)).toBe(null);
        expect(getCoordinates(undefined)).toBe(null);
    });
});

const FLOAT_FIELDS = {
    partner_latitude: { type: "float", store: true, searchable: true },
    partner_longitude: { type: "float", store: true, searchable: true },
};

const CHAR_FIELDS = {
    geo_lat: { type: "char", store: true, searchable: true },
    geo_lng: { type: "char", store: true, searchable: true },
};

describe("buildLocatedDomain", () => {
    test("excludes only the (0, 0) pair for numeric fields", () => {
        // Regression for issue #87: "!= False" on a Float is "!= 0"
        // (Odoo falsy_value), so it must NOT be used on both axes.
        const domain = buildLocatedDomain(
            [["country_id", "=", 1]],
            "partner_latitude",
            "partner_longitude",
            FLOAT_FIELDS
        );
        expect(domain).toEqual([
            ["country_id", "=", 1],
            "|",
            ["partner_latitude", "!=", 0],
            ["partner_longitude", "!=", 0],
        ]);
        expect(
            domain.some(
                (leaf) => Array.isArray(leaf) && leaf[0].startsWith("partner_") && leaf[2] === false
            )
        ).toBe(false);
    });

    test("keeps an OR domain intact at the front", () => {
        const domain = ["|", ["name", "=", "A"], ["name", "=", "B"]];
        expect(
            buildLocatedDomain(domain, "partner_latitude", "partner_longitude", FLOAT_FIELDS)
        ).toEqual([
            ...domain,
            "|",
            ["partner_latitude", "!=", 0],
            ["partner_longitude", "!=", 0],
        ]);
    });

    test("text fields get a real null check plus the (0, 0) exclusion", () => {
        // On Char, "!= False" means "!= ''" (falsy_value is ''), so it is a
        // null check that still keeps '0' values.
        expect(
            buildLocatedDomain([["id", "=", 7]], "geo_lat", "geo_lng", CHAR_FIELDS)
        ).toEqual([
            ["id", "=", 7],
            ["geo_lat", "!=", false],
            ["geo_lng", "!=", false],
            "|",
            ["geo_lat", "!=", 0],
            ["geo_lng", "!=", 0],
        ]);
    });

    test("mixed numeric/text fields only null-check the text axis", () => {
        const mixed = {
            partner_latitude: FLOAT_FIELDS.partner_latitude,
            geo_lng: CHAR_FIELDS.geo_lng,
        };
        expect(
            buildLocatedDomain([], "partner_latitude", "geo_lng", mixed)
        ).toEqual([
            ["geo_lng", "!=", false],
            "|",
            ["partner_latitude", "!=", 0],
            ["geo_lng", "!=", 0],
        ]);
    });

    test("skips the filter for unsafe or unknown coordinate fields", () => {
        const domain = [["active", "=", true]];
        const nonStored = {
            partner_latitude: { type: "float", store: false, searchable: true },
            partner_longitude: { type: "float", store: false, searchable: true },
        };
        const nonSearchable = {
            partner_latitude: { type: "float", store: true, searchable: false },
            partner_longitude: { type: "float", store: true, searchable: false },
        };
        const unknownType = {
            partner_latitude: { type: "selection", store: true, searchable: true },
            partner_longitude: { type: "selection", store: true, searchable: true },
        };
        expect(
            buildLocatedDomain(domain, "partner_latitude", "partner_longitude", nonStored)
        ).toBe(domain);
        expect(
            buildLocatedDomain(domain, "partner_latitude", "partner_longitude", nonSearchable)
        ).toBe(domain);
        expect(
            buildLocatedDomain(domain, "partner_latitude", "partner_longitude", unknownType)
        ).toBe(domain);
        expect(
            buildLocatedDomain(domain, "unknown_lat", "unknown_lng", FLOAT_FIELDS)
        ).toBe(domain);
        expect(
            buildLocatedDomain(domain, "partner_latitude", "partner_longitude", {})
        ).toBe(domain);
    });
});
