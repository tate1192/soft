/** @odoo-module **/

import { describe, expect, test } from "@odoo/hoot";

import { MAP_STATE_KEYS, exportMapState } from "@soft_web_map/js/map_controller";
import { getModelParams } from "@soft_web_map/js/map_view";

const VIEW = {
    ArchParser: class {
        parse() {
            return { fieldNames: ["display_name"], limit: 40 };
        }
    },
};

const CONFIG = {
    views: [
        [false, "list"],
        [false, "form"],
    ],
    getDisplayName: () => "Contacts",
};

function genericProps(extra = {}) {
    return {
        arch: {},
        resModel: "res.partner",
        fields: { display_name: { type: "char" } },
        context: { lang: "en_US" },
        limit: 80,
        ...extra,
    };
}

describe("exportMapState", () => {
    test("exports only transient search keys", () => {
        const metaData = {
            offset: 40,
            limit: 80,
            domain: [["active", "=", true]],
            context: { lang: "tr_TR" },
            orderBy: [{ name: "name", asc: true }],
            groupBy: [],
            comparison: null,
            fields: { huge: "metadata" },
            isAlive: () => true,
            sampleORM: {},
            hasFormView: true,
        };
        const state = exportMapState(metaData);
        expect(Object.keys(state).sort()).toEqual([...MAP_STATE_KEYS].sort());
        expect(state.offset).toBe(40);
        expect(state.domain).toEqual([["active", "=", true]]);
        expect("fields" in state).toBe(false);
        expect("isAlive" in state).toBe(false);
        expect("sampleORM" in state).toBe(false);
    });

    test("skips undefined values", () => {
        expect(exportMapState({ offset: 0, domain: undefined })).toEqual({ offset: 0 });
    });
});

describe("getModelParams", () => {
    test("builds fresh configuration on first load", () => {
        const params = getModelParams(genericProps(), VIEW, CONFIG);
        expect(params.resModel).toBe("res.partner");
        expect(params.hasFormView).toBe(true);
        expect(params.limit).toBe(40);
        expect(params.offset).toBe(0);
        expect(params.panelTitle).toBe("Contacts");
        expect(params.fields).toEqual({ display_name: { type: "char" } });
    });

    test("merges saved state over fresh configuration on restore", () => {
        const state = {
            offset: 40,
            limit: 25,
            domain: [["id", ">", 3]],
            orderBy: [{ name: "name", asc: false }],
            fields: { stale: true },
            isAlive: () => false,
            sampleORM: { transient: true },
        };
        const params = getModelParams(genericProps({ state }), VIEW, CONFIG);
        expect(params.offset).toBe(40);
        expect(params.limit).toBe(25);
        expect(params.domain).toEqual([["id", ">", 3]]);
        expect(params.orderBy).toEqual([{ name: "name", asc: false }]);
        // Static configuration always comes from the current view, not from
        // the saved state.
        expect(params.fields).toEqual({ display_name: { type: "char" } });
        expect(params.hasFormView).toBe(true);
        expect(params.resModel).toBe("res.partner");
        expect("isAlive" in params).toBe(false);
        expect("sampleORM" in params).toBe(false);
    });

    test("an empty state does not discard the configuration", () => {
        const params = getModelParams(genericProps({ state: {} }), VIEW, CONFIG);
        expect(params.limit).toBe(40);
        expect(params.offset).toBe(0);
        expect(params.hasFormView).toBe(true);
    });
});
