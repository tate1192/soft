/** @odoo-module **/

import { Component, onWillStart } from "@odoo/owl";

import { loadBundle } from "@web/core/assets";
import { useService } from "@web/core/utils/hooks";
import { useModelWithSampleData } from "@web/model/model";
import { useSetupAction } from "@web/search/action_hook";
import { Layout } from "@web/search/layout";
import { usePager } from "@web/search/pager_hook";
import { SearchBar } from "@web/search/search_bar/search_bar";
import { useSearchBarToggler } from "@web/search/search_bar/search_bar_toggler";
import { CogMenu } from "@web/search/cog_menu/cog_menu";
import { standardViewProps } from "@web/views/standard_view_props";

// Only transient search state is exported when the action is left. Static
// configuration (field metadata, arch info, helper functions such as
// `isAlive`) is rebuilt from the view on restore instead of being stored.
export const MAP_STATE_KEYS = [
    "offset",
    "limit",
    "domain",
    "context",
    "orderBy",
    "groupBy",
    "comparison",
];

export function exportMapState(metaData) {
    const state = {};
    for (const key of MAP_STATE_KEYS) {
        if (metaData[key] !== undefined) {
            state[key] = metaData[key];
        }
    }
    return state;
}

export class MapController extends Component {
    static template = "soft_web_map.MapView";
    static components = { Layout, SearchBar, CogMenu };
    static props = {
        ...standardViewProps,
        Model: Function,
        modelParams: Object,
        Renderer: Function,
        buttonTemplate: String,
    };

    setup() {
        this.action = useService("action");
        this.model = useModelWithSampleData(this.props.Model, this.props.modelParams);

        useSetupAction({
            getLocalState: () => exportMapState(this.model.metaData),
        });

        usePager(() => this.pagerProps);

        onWillStart(async () => {
            try {
                await loadBundle("soft_web_map.assets_leaflet");
            } catch (error) {
                // Keep the action alive when the bundle cannot be fetched:
                // the renderer reports a friendly error when the Leaflet
                // global is missing (see MapRenderer.initializeMap).
                console.error("soft_web_map: failed to load the Leaflet assets", error);
            }
        });

        this.searchBarToggler = useSearchBarToggler();
    }

    get pagerProps() {
        return {
            offset: this.model.metaData.offset,
            limit: this.model.metaData.limit,
            total: this.model.data.count,
            onUpdate: ({ offset, limit }) => this.model.load({ offset, limit }),
        };
    }

    get rendererProps() {
        return {
            model: this.model,
            onMarkerClick: (recordId, newWindow) => this.openRecord(recordId, newWindow),
        };
    }

    /**
     * Open a record in the form view.
     *
     * When the current action has no form view, ``switchView`` would raise a
     * ViewNotFoundError; open a standalone form action instead.
     *
     * @param {Number} recordId record id
     * @param {Boolean} [newWindow] open in a new browser window
     */
    openRecord(recordId, newWindow) {
        if (recordId === undefined || recordId === null) {
            return;
        }
        if (this.model.metaData.hasFormView === false) {
            this.action.doAction(
                {
                    type: "ir.actions.act_window",
                    res_model: this.props.resModel,
                    res_id: recordId,
                    views: [[false, "form"]],
                    target: "current",
                },
                { newWindow }
            );
            return;
        }
        this.action.switchView("form", { resId: recordId }, { newWindow });
    }
}
