/** @odoo-module **/

import { describe, expect, test } from "@odoo/hoot";
import { parseXML } from "@web/core/utils/xml";

import { MapArchParser } from "@soft_web_map/js/map_arch_parser";

const FIELDS = {
    display_name: { type: "char" },
    partner_latitude: { type: "float" },
    partner_longitude: { type: "float" },
    display_address: { type: "char" },
    street: { type: "char" },
    street2: { type: "char" },
    zip: { type: "char" },
    city: { type: "char" },
    state_id: { type: "many2one" },
    country_id: { type: "many2one" },
    company_id: { type: "many2one" },
    email: { type: "char" },
    phone: { type: "char" },
    mobile: { type: "char" },
};

function parse(arch, fields = FIELDS) {
    return new MapArchParser().parse(parseXML(arch), fields);
}

function has(info, name) {
    return info.fieldNames.includes(name);
}

/**
 * Parse an arch that is expected to emit diagnostic warnings, without letting
 * those warnings pollute the Hoot console log.
 */
function parseQuietly(arch, fields = FIELDS) {
    const hadOwn = Object.prototype.hasOwnProperty.call(console, "warn");
    const original = console.warn;
    const warnings = [];
    console.warn = (...args) => warnings.push(args.join(" "));
    try {
        return { info: parse(arch, fields), warnings };
    } finally {
        if (hadOwn) {
            console.warn = original;
        } else {
            delete console.warn;
        }
    }
}

describe("MapArchParser", () => {
    test("fetches display_address when the model defines it", () => {
        // Regression: the renderer prefers display_address in popups but the
        // field was never requested from search_read.
        const info = parse("<leaflet_map/>");
        expect(has(info, "display_address")).toBe(true);
    });

    test("does not fetch display_address on models without the field", () => {
        const fields = { ...FIELDS };
        delete fields.display_address;
        const info = parse("<leaflet_map/>", fields);
        expect(has(info, "display_address")).toBe(false);
    });

    test("only fetches fields that the popup and sidebar consume", () => {
        const info = parse("<leaflet_map/>");
        expect(has(info, "zip")).toBe(true);
        expect(has(info, "email")).toBe(true);
        expect(has(info, "phone")).toBe(true);
        expect(has(info, "mobile")).toBe(false);
        expect(has(info, "company_id")).toBe(false);
    });

    test("hide_address skips address fields and display_address", () => {
        const info = parse('<leaflet_map hide_address="1"/>');
        expect(info.hideAddress).toBe(true);
        expect(has(info, "display_address")).toBe(false);
        expect(has(info, "street")).toBe(false);
        expect(has(info, "city")).toBe(false);
    });

    test("keeps explicit fields and warns about unknown ones", () => {
        const { info, warnings } = parseQuietly(
            '<leaflet_map><field name="email"/><field name="does_not_exist"/></leaflet_map>'
        );
        expect(has(info, "email")).toBe(true);
        expect(has(info, "does_not_exist")).toBe(false);
        expect(warnings.length).toBe(1);
    });

    test("warns and falls back when a coordinate field is unknown", () => {
        const { info, warnings } = parseQuietly(
            '<leaflet_map latitude="nope" longitude="also_nope"/>'
        );
        expect(info.latitudeField).toBe("partner_latitude");
        expect(info.longitudeField).toBe("partner_longitude");
        expect(warnings.length).toBe(2);
    });

    test("clamps numeric attributes", () => {
        const info = parse(
            '<leaflet_map limit="5000" zoom="99" clustering_radius="9999"/>'
        );
        expect(info.limit).toBe(1000);
        expect(info.zoomLevel).toBe(18);
        expect(info.clusteringRadius).toBe(500);
    });

    test("reads the options block", () => {
        const info = parse(
            '<leaflet_map><options><tile_layer url="https://tiles.example/{z}/{x}/{y}.png"/>' +
                '<clustering enabled="1" radius="80"/></options></leaflet_map>'
        );
        expect(info.customTileUrl).toBe("https://tiles.example/{z}/{x}/{y}.png");
        expect(info.clustering).toBe(true);
        expect(info.clusteringRadius).toBe(80);
    });

    test("uses the default select/fit zoom levels", () => {
        const info = parse("<leaflet_map/>");
        expect(info.selectZoom).toBe(15);
        expect(info.fitMaxZoom).toBe(15);
    });

    test("reads and clamps select_zoom and fit_max_zoom", () => {
        const info = parse('<leaflet_map select_zoom="12" fit_max_zoom="10"/>');
        expect(info.selectZoom).toBe(12);
        expect(info.fitMaxZoom).toBe(10);

        const clamped = parse('<leaflet_map select_zoom="99" fit_max_zoom="0"/>');
        expect(clamped.selectZoom).toBe(18);
        expect(clamped.fitMaxZoom).toBe(1);
    });

    test("accepts only plain CSS lengths for map_height", () => {
        expect(parse('<leaflet_map map_height="500px"/>').mapHeight).toBe("500px");
        expect(parse('<leaflet_map map_height=" 60vh "/>').mapHeight).toBe("60vh");

        const { info, warnings } = parseQuietly(
            '<leaflet_map map_height="500px; background:url(evil)"/>'
        );
        expect(info.mapHeight).toBe(null);
        expect(warnings.length).toBe(1);
    });
});
