/** @odoo-module **/

/**
 * Helpers for the "Open in Google Maps" directions link.
 *
 * Kept free of OWL/Leaflet imports so the URL builder can be unit tested.
 */

// Google Maps URLs (api=1) accept at most 3 waypoints in addition to the
// destination. Capping the points also keeps the URL below browser limits.
export const MAX_WAYPOINTS = 3;

/**
 * Build a Google Maps directions URL from a list of coordinates.
 *
 * The last usable point becomes the destination, the preceding ones are
 * waypoints. Extra points are dropped instead of producing an invalid URL.
 *
 * @param {Array<{lat: number, lng: number}>} points
 * @param {number} [maxWaypoints]
 * @returns {string}
 */
export function buildDirectionsUrl(points, maxWaypoints = MAX_WAYPOINTS) {
    const usable = points.slice(0, maxWaypoints + 1);
    const params = new URLSearchParams({ api: "1" });
    if (usable.length) {
        if (usable.length > 1) {
            params.set(
                "waypoints",
                usable
                    .slice(0, -1)
                    .map((coords) => `${coords.lat},${coords.lng}`)
                    .join("|")
            );
        }
        const destination = usable.at(-1);
        params.set("destination", `${destination.lat},${destination.lng}`);
    }
    return `https://www.google.com/maps/dir/?${params.toString()}`;
}
