/** @odoo-module **/

import { Component, useRef } from "@odoo/owl";
import { useModelWithSampleData } from "@web/model/model";
import { useSetupAction } from "@web/search/action_hook";
import { Layout } from "@web/search/layout";
import { SearchBar } from "@web/search/search_bar/search_bar";
import { useSearchBarToggler } from "@web/search/search_bar/search_bar_toggler";
import { CogMenu } from "@web/search/cog_menu/cog_menu";
import { standardViewProps } from "@web/views/standard_view_props";

export class SoftGridController extends Component {
    static template = "soft_grid_view.Controller";
    static components = { Layout, SearchBar, CogMenu };
    static props = {
        ...standardViewProps,
        Model: Function,
        Renderer: Function,
        archInfo: Object,
        modelParams: Object,
    };

    setup() {
        this.model = useModelWithSampleData(this.props.Model, this.props.modelParams);
        useSetupAction({
            rootRef: useRef("root"),
            getLocalState: () => ({ model: { rangeIndex: this.model.state.rangeIndex } }),
            getContext: () => ({}),
        });
        this.searchBarToggler = useSearchBarToggler();
    }
}
