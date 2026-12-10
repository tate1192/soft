/** @odoo-module **/

import { registry } from "@web/core/registry";

import { SoftGridArchParser } from "./grid_arch_parser";
import { SoftGridController } from "./grid_controller";
import { SoftGridModel } from "./grid_model";
import { SoftGridRenderer } from "./grid_renderer";

export const softGridView = {
    type: "grid",
    display_name: "Grid",
    icon: "fa fa-th",
    multiRecord: false,
    ArchParser: SoftGridArchParser,
    Controller: SoftGridController,
    Model: SoftGridModel,
    Renderer: SoftGridRenderer,
    searchMenuTypes: ["filter", "groupBy", "favorite"],

    props: (genericProps, view) => {
        const { arch, fields, resModel } = genericProps;
        const archInfo = new view.ArchParser().parse(arch, fields);
        return {
            ...genericProps,
            archInfo,
            modelParams: {
                resModel,
                archInfo,
                fields,
                localState: genericProps.state,
            },
            Model: view.Model,
            Renderer: view.Renderer,
        };
    },
};

registry.category("views").add("grid", softGridView);
