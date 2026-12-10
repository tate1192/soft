/** @odoo-module **/

import { visitXML } from "@web/core/utils/xml";

const TEMPORAL_TYPES = new Set(["date", "datetime"]);
const NUMERIC_TYPES = new Set(["integer", "float", "monetary"]);

const DEFAULT_RANGES = [
    { name: "day", string: "Day", span: "day", step: "day" },
    { name: "week", string: "Week", span: "week", step: "day" },
    { name: "month", string: "Month", span: "month", step: "day" },
    { name: "year", string: "Year", span: "year", step: "month" },
];

function isTrue(value) {
    return ["1", "true", "True"].includes(value);
}

/**
 * Parse the architecture of a grid view.
 *
 * Two dialects are accepted: the `<field type="row|col|measure"/>` dialect of
 * the enterprise grid view, and the `row_field`/`col_field`/`value_field`
 * attributes used by community implementations.
 */
export class SoftGridArchParser {
    parse(arch, fields) {
        const gridNode = arch.tagName === "grid" ? arch : arch.querySelector("grid");
        if (!gridNode) {
            throw new Error("A grid view must have a <grid> root element.");
        }

        const info = {
            title: gridNode.getAttribute("string") || undefined,
            editable: isTrue(gridNode.getAttribute("editable")),
            displayEmpty: isTrue(gridNode.getAttribute("display_empty")),
            hideLineTotal: isTrue(gridNode.getAttribute("hide_line_total")),
            hideColumnTotal: isTrue(gridNode.getAttribute("hide_column_total")),
            rowFields: [],
            colField: null,
            measureField: null,
            measureWidget: null,
            readonlyField: null,
            ranges: [],
            defaultRangeIndex: 0,
        };

        const attributeRow = gridNode.getAttribute("row_field");
        const attributeCol = gridNode.getAttribute("col_field");
        const attributeValue = gridNode.getAttribute("value_field");
        if (attributeRow && attributeCol && attributeValue) {
            info.rowFields = attributeRow
                .split(",")
                .map((name) => name.trim())
                .filter(Boolean);
            info.colField = attributeCol.trim();
            info.measureField = attributeValue.trim();
        }

        visitXML(gridNode, (node) => {
            if (node === gridNode || node.tagName === "range") {
                return;
            }
            if (node.tagName !== "field") {
                throw new Error(`Invalid element <${node.tagName}> in a grid view.`);
            }
            const name = node.getAttribute("name");
            const type = node.getAttribute("type");
            if (!fields[name]) {
                throw new Error(`Field "${name}" used in the grid view is not defined.`);
            }
            if (type === "row") {
                info.rowFields.push(name);
            } else if (type === "col") {
                info.colField = name;
                if (TEMPORAL_TYPES.has(fields[name].type)) {
                    const ranges = [...node.querySelectorAll("range")].map((rangeNode) => ({
                        name: rangeNode.getAttribute("name"),
                        string: rangeNode.getAttribute("string") || rangeNode.getAttribute("name"),
                        span: rangeNode.getAttribute("span"),
                        step: rangeNode.getAttribute("step"),
                        isDefault: isTrue(rangeNode.getAttribute("default")),
                    }));
                    info.ranges = ranges.length ? ranges : DEFAULT_RANGES.map((r) => ({ ...r }));
                }
            } else if (type === "measure") {
                info.measureField = name;
                info.measureWidget = node.getAttribute("widget");
            } else if (type === "readonly") {
                info.readonlyField = name;
            }
        });

        if (!info.rowFields.length) {
            throw new Error("A grid view needs at least one field of type 'row'.");
        }
        if (!info.colField) {
            throw new Error("A grid view needs a field of type 'col'.");
        }
        if (!info.measureField) {
            throw new Error("A grid view needs a field of type 'measure'.");
        }
        if (!NUMERIC_TYPES.has(fields[info.measureField].type)) {
            throw new Error(
                `The measure field "${info.measureField}" must be a numeric field.`
            );
        }
        if (TEMPORAL_TYPES.has(fields[info.colField].type) && !info.ranges.length) {
            info.ranges = DEFAULT_RANGES.map((r) => ({ ...r }));
        }
        info.defaultRangeIndex = Math.max(
            0,
            info.ranges.findIndex((range) => range.isDefault)
        );
        info.rowFields = [...new Set(info.rowFields)];
        return info;
    }
}
