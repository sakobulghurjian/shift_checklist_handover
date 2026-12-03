/* Copyright (C) 2026 Yerevan Digital Co
 * License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html) */

import * as Chrome from "@point_of_sale/../tests/pos/tours/utils/chrome_util";
import * as Dialog from "@point_of_sale/../tests/generic_helpers/dialog_util";
import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("pos_shift_checklist_no_shift", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            Chrome.clickMenuOption("Close Register"),
            Chrome.closeRegisterPopupIsShown(),
            {
                content: "The missing shift is a warning, also for an administrator who can close",
                trigger:
                    ".modal .close-pos-popup .o_sch_closing_status.alert-warning:contains('no running shift'):has(i[data-icon='warning'])",
            },
        ].flat(),
});

registry.category("web_tour.tours").add("pos_shift_checklist_closing_block", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            Chrome.clickMenuOption("Close Register"),
            Chrome.closeRegisterPopupIsShown(),
            {
                content: "The closing popup shows the checklist status",
                trigger:
                    ".modal .close-pos-popup .o_sch_closing_status.alert-warning:contains('1/2'):contains('1 required item(s) open')",
            },
            {
                content: "Try to close the register",
                trigger: ".modal .close-pos-popup .modal-footer .btn-primary:contains('Close Register')",
                run: "click",
            },
            {
                content: "The block dialog lists the missing item",
                trigger:
                    ".modal:not(.o_inactive_modal) .modal-title:contains('Shift checklist not finished')",
            },
            {
                content: "The missing item is named",
                trigger: ".modal:not(.o_inactive_modal) .modal-body:contains('SCH tour count drawer')",
            },
            {
                content: "Dismiss the dialog",
                trigger: ".modal:not(.o_inactive_modal) .modal-footer .btn-secondary:contains('Close')",
                run: "click",
            },
            {
                content: "The closing popup is still open",
                trigger: ".modal .close-pos-popup .o_sch_closing_status",
            },
        ].flat(),
});
