/** @odoo-module **/

import { reactive } from "@odoo/owl";
import { Model } from "@web/model/model";

/**
 * Shift an ISO date (YYYY-MM-DD) by a number of periods.
 *
 * @param {string} isoDate
 * @param {string} span day | week | month | year
 * @param {number} count
 * @returns {string}
 */
function shiftDate(isoDate, span, count) {
    const [year, month, day] = isoDate.split("-").map(Number);
    const date = new Date(Date.UTC(year, month - 1, day));
    if (span === "day") {
        date.setUTCDate(date.getUTCDate() + count);
    } else if (span === "week") {
        date.setUTCDate(date.getUTCDate() + 7 * count);
    } else if (span === "month") {
        date.setUTCMonth(date.getUTCMonth() + count);
    } else {
        date.setUTCFullYear(date.getUTCFullYear() + count);
    }
    return date.toISOString().slice(0, 10);
}

/**
 * Model of the grid view: loads the aggregated matrix and writes cells back.
 */
export class SoftGridModel extends Model {
    setup(params) {
        this.resModel = params.resModel;
        this.archInfo = params.archInfo;
        this.fields = params.fields;
        this.domain = [];
        this.groupBy = [];
        this.state = reactive({
            rangeIndex: params.archInfo.defaultRangeIndex,
            range: { start: false, span: "week", step: "day", label: "", temporal: true },
            columns: [],
            rows: [],
            columnTotals: {},
            grandTotal: 0,
            measure: { name: params.archInfo.measureField, type: "float", digits: 2 },
            loading: true,
            empty: true,
            truncated: false,
            rowLimit: 0,
        });
    }

    get ranges() {
        return this.archInfo.ranges;
    }

    get activeRange() {
        return this.ranges[this.state.rangeIndex] || this.ranges[0];
    }

    /**
     * Row fields: the arch ones plus the active search "Group By" entries.
     * Date fields cannot be rows (they are handled as columns).
     */
    get rowFields() {
        const extra = (this.groupBy || [])
            .map((spec) => spec.split(":")[0])
            .filter((name) => {
                const field = this.fields[name];
                return (
                    name !== this.archInfo.colField &&
                    field &&
                    !["date", "datetime"].includes(field.type)
                );
            });
        return [...new Set([...this.archInfo.rowFields, ...extra])];
    }

    async load(searchParams = {}) {
        this.domain = searchParams.domain || this.domain || [];
        this.groupBy = searchParams.groupBy || this.groupBy || [];
        await this.fetch();
    }

    async fetch(start) {
        const range = this.activeRange || { span: "week", step: "day" };
        this.state.loading = true;
        try {
            const data = await this.orm.call(this.resModel, "soft_grid_read", [], {
                domain: this.domain,
                row_fields: this.rowFields,
                col_field: this.archInfo.colField,
                measure_field: this.archInfo.measureField,
                start: start ?? this.state.range.start ?? false,
                span: range.span,
                step: range.step,
                readonly_field: this.archInfo.readonlyField || false,
            });
            Object.assign(this.state, {
                columns: data.columns,
                rows: data.rows,
                columnTotals: data.column_totals,
                grandTotal: data.grand_total,
                measure: data.measure,
                range: data.range,
                empty: data.empty,
                truncated: data.truncated,
                rowLimit: data.row_limit,
            });
        } finally {
            this.state.loading = false;
        }
        this.notify();
    }

    async setRange(index) {
        this.state.rangeIndex = index;
        await this.fetch(false);
    }

    async shift(count) {
        const { start, span } = this.state.range;
        if (!start) {
            return;
        }
        await this.fetch(shiftDate(start, span, count));
    }

    async previous() {
        await this.shift(-1);
    }

    async next() {
        await this.shift(1);
    }

    async today() {
        await this.fetch(false);
    }

    /**
     * Write a new value in a cell, then reload the aggregated data.
     *
     * @param {Object} cell server description of the cell (value and domain)
     * @param {number} value new value typed by the user
     */
    async updateCell(cell, value) {
        const diff = (value || 0) - (cell.value || 0);
        if (!diff) {
            return;
        }
        await this.orm.call(this.resModel, "grid_update_cell", [
            cell.domain,
            this.state.measure.name,
            diff,
        ]);
        await this.fetch(this.state.range.start);
    }
}
