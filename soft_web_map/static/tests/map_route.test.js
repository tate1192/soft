/** @odoo-module **/

import { describe, expect, test } from "@odoo/hoot";

import { MAX_WAYPOINTS, buildDirectionsUrl } from "@soft_web_map/js/map_route";

const POINTS = [
    { lat: 39.9334, lng: 32.8597 },
    { lat: 41.0082, lng: 28.9784 },
    { lat: 38.4237, lng: 27.1428 },
    { lat: 40.1824, lng: 29.0676 },
    { lat: 36.8841, lng: 30.7056 },
    { lat: 37.8746, lng: 32.4932 },
];

describe("buildDirectionsUrl", () => {
    test("caps the number of waypoints and keeps the URL short", () => {
        const url = buildDirectionsUrl(POINTS);
        expect(url.startsWith("https://www.google.com/maps/dir/?api=1")).toBe(true);
        const params = new URLSearchParams(url.split("?")[1]);
        expect(params.get("waypoints").split("|").length).toBe(MAX_WAYPOINTS);
        expect(params.get("destination")).toBe("40.1824,29.0676");
    });

    test("uses the last point as the destination", () => {
        const url = buildDirectionsUrl(POINTS.slice(0, 2));
        const params = new URLSearchParams(url.split("?")[1]);
        expect(params.get("waypoints")).toBe("39.9334,32.8597");
        expect(params.get("destination")).toBe("41.0082,28.9784");
    });

    test("a single point produces a destination without waypoints", () => {
        const params = new URLSearchParams(buildDirectionsUrl(POINTS.slice(0, 1)).split("?")[1]);
        expect(params.get("destination")).toBe("39.9334,32.8597");
        expect(params.has("waypoints")).toBe(false);
    });

    test("an empty list still produces a valid URL", () => {
        expect(buildDirectionsUrl([])).toBe("https://www.google.com/maps/dir/?api=1");
    });

    test("honours a custom waypoint limit", () => {
        const params = new URLSearchParams(buildDirectionsUrl(POINTS, 1).split("?")[1]);
        expect(params.get("waypoints")).toBe("39.9334,32.8597");
        expect(params.get("destination")).toBe("41.0082,28.9784");
    });
});
