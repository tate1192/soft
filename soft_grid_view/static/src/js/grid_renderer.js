/** @odoo-module **/

import { _t } from "@web/core/l10n/translation";
import { useBus, useService } from "@web/core/utils/hooks";
import {
    formatFloat,
    formatFloatTime,
    formatInteger,
    formatMonetary,
} from "@web/views/fields/formatters";

import { Component, useEffect, useRef, useState } from "@odoo/owl";

export class SoftGridRenderer extends Component {
    static template = "soft_grid_view.Renderer";
    static props = {
        model: Object,
        archInfo: Object,
        fields: Object,
    };

    setup() {
        this.notification = useService("notification");
        this.tableRef = useRef("table");
        this.inputRef = useRef("cellInput");
        this.state = useState({ editing: null, draft: "" });
        // The model is not a component: re-render whenever it reloads its data.
        useBus(this.model.bus, "update", () => this.render(true));

        useEffect(
            () => {
                if (this.state.editing && this.inputRef.el) {
                    this.inputRef.el.focus();
                    this.inputRef.el.select();
                }
            },
            () => [this.state.editing]
        );
    }

    get model() {
        return this.props.model;
    }

    get archInfo() {
        return this.props.archInfo;
    }

    /** Translation helper used by the template. */
    get _t() {
        return _t;
    }

    /** Labels translated in JavaScript so the i18n export extracts them. */
    get totalLabel() {
        return _t("Total");
    }

    get emptyLabel() {
        return _t("No data to display.");
    }

    get truncationNotice() {
        return _t("Only the first %(limit)s rows are displayed.", {
            limit: this.model.state.rowLimit,
        });
    }

    // ------------------------------------------------------------------
    // Formatting
    // ------------------------------------------------------------------
    format(value) {
        if (value === false || value === null || value === undefined || value === 0) {
            return "";
        }
        const measure = this.model.state.measure;
        if (this.props.archInfo.measureWidget === "float_time") {
            return formatFloatTime(value);
        }
        if (measure.type === "monetary") {
            return formatMonetary(value, { currencyId: measure.currency_id });
        }
        if (measure.type === "integer") {
            return formatInteger(value);
        }
        return formatFloat(value, { digits: [16, measure.digits || 2] });
    }

    formatCell(row, column) {
        const cell = row.cells[column.key];
        return cell ? this.format(cell.value) : "";
    }

    formatReadonly(row, column) {
        const cell = row.cells[column.key];
        return cell && cell.readonly ? this.format(cell.readonly) : "";
    }

    // ------------------------------------------------------------------
    // Edition
    // ------------------------------------------------------------------
    isEditing(row, column) {
        const editing = this.state.editing;
        return !!editing && editing.rowKey === row.key && editing.colKey === column.key;
    }

    onCellClick(row, column) {
        if (!this.props.archInfo.editable || this.isEditing(row, column)) {
            return;
        }
        const cell = row.cells[column.key];
        const value = cell ? cell.value : 0;
        this.state.draft =
            this.props.archInfo.measureWidget === "float_time" && value
                ? formatFloatTime(value)
                : value
                  ? String(value)
                  : "";
        this.state.editing = { rowKey: row.key, colKey: column.key };
    }

    parseDraft(draft) {
        const trimmed = (draft || "").trim();
        if (!trimmed) {
            return 0;
        }
        if (this.props.archInfo.measureWidget === "float_time" && trimmed.includes(":")) {
            const [hours, minutes] = trimmed.split(":");
            const value = Number(hours || 0) + Number(minutes || 0) / 60;
            return Number.isNaN(value) ? null : value;
        }
        const value = Number(trimmed.replace(",", "."));
        return Number.isNaN(value) ? null : value;
    }

    async onCellBlur(row, column) {
        if (!this.isEditing(row, column)) {
            return;
        }
        await this.commit(row, column);
    }

    async onInputKeydown(ev, row, column) {
        if (ev.key === "Enter") {
            ev.preventDefault();
            ev.stopPropagation();
            await this.commit(row, column);
        } else if (ev.key === "Escape") {
            ev.preventDefault();
            ev.stopPropagation();
            this.cancel();
        }
    }

    cancel() {
        this.state.editing = null;
        this.state.draft = "";
    }

    async commit(row, column) {
        const value = this.parseDraft(this.state.draft);
        const cell = row.cells[column.key];
        this.cancel();
        if (value === null || !cell) {
            return;
        }
        try {
            await this.model.updateCell(cell, value);
        } catch (error) {
            // UserError messages travel in ``data.message``.
            const message =
                (error && error.data && error.data.message) ||
                (error && error.message) ||
                _t("The cell could not be updated.");
            this.notification.add(message, { type: "danger" });
        }
    }

    // ------------------------------------------------------------------
    // Keyboard navigation
    // ------------------------------------------------------------------
    onCellKeydown(ev, row, column) {
        if (ev.target.closest(".o_soft_grid_input")) {
            // The cell input keeps its own key handling (text cursor, Enter,
            // Escape); arrow keys must not move the focus to another cell.
            return;
        }
        const cell = ev.target.closest("td");
        if (!cell) {
            return;
        }
        let target = null;
        if (ev.key === "ArrowRight") {
            target = cell.nextElementSibling;
        } else if (ev.key === "ArrowLeft") {
            target = cell.previousElementSibling;
        } else if (ev.key === "ArrowDown") {
            const nextRow = cell.parentElement.nextElementSibling;
            target = nextRow && nextRow.children[cell.cellIndex];
        } else if (ev.key === "ArrowUp") {
            const previousRow = cell.parentElement.previousElementSibling;
            target = previousRow && previousRow.children[cell.cellIndex];
        } else if (ev.key === "Enter") {
            ev.preventDefault();
            this.onCellClick(row, column);
            return;
        }
        if (target && target.classList.contains("o_soft_grid_cell")) {
            ev.preventDefault();
            target.focus();
        }
    }

    // ------------------------------------------------------------------
    // Toolbar
    // ------------------------------------------------------------------
    async onRangeClick(index) {
        if (index !== this.model.state.rangeIndex) {
            await this.model.setRange(index);
        }
    }

    async onPrevious() {
        await this.model.previous();
    }

    async onNext() {
        await this.model.next();
    }

    async onToday() {
        await this.model.today();
    }
}
