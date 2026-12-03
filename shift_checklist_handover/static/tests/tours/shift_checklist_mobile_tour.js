/* Copyright (C) 2026 Yerevan Digital Co
 * License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html) */

import { registry } from "@web/core/registry";

const card = (name) => `.o_field_one2many .o_kanban_record:contains("${name}")`;

registry.category("web_tour.tours").add("shift_checklist_mobile_done", {
    steps: () => [
        {
            content: "On a small screen the checklist items are shown as cards",
            trigger: card("Tour unlock door"),
        },
        {
            content: "Tap the big Done button",
            trigger: `${card("Tour unlock door")} button[name="action_done"]`,
            run: "click",
        },
        {
            content: "The item is done and its buttons are gone",
            trigger: `${card("Tour unlock door")}:not(:has(button[name="action_done"])) .badge:contains("Done")`,
        },
        {
            content: "Open the item that needs a note",
            trigger: `${card("Tour count float")} .badge:contains("Note")`,
            run: "click",
        },
        {
            content: "Enter the note in the dialog",
            trigger: ".modal .o_field_widget[name='note'] textarea",
            run: "edit Float 150 counted",
        },
        {
            content: "Finish the item from the dialog",
            trigger: ".modal button[name='action_done']",
            run: "click",
        },
        {
            content: "The second item is done too",
            trigger: `${card("Tour count float")}:not(:has(button[name="action_done"])) .badge:contains("Done")`,
        },
    ],
});

registry.category("web_tour.tours").add("shift_checklist_form_create", {
    steps: () => [
        {
            content: "Pick the shift point",
            trigger: ".o_form_view .o_field_widget[name='point_id'] input",
            run: "edit SCH Form Point",
        },
        {
            content: "Select it in the dropdown",
            trigger: ".o-autocomplete--dropdown-menu li:contains('SCH Form Point')",
            run: "click",
        },
        {
            content: "Save the new shift",
            trigger: ".o_form_view .o_form_button_save",
            run: "click",
        },
        {
            content: "The shift got its number",
            trigger: ".o_form_view .o_field_widget[name='name']:contains('SH/')",
        },
        {
            content: "Its checklist was copied from the point",
            trigger: ".o_form_view .o_field_one2many td:contains('SCH form task')",
        },
    ],
});

const row = "tr.o_data_row:contains('SCH photo task')";

registry.category("web_tour.tours").add("shift_checklist_desktop_photo", {
    steps: () => [
        {
            content: "Items without a photo have no photo control",
            trigger: "tr.o_data_row:contains('SCH plain task') td[name='photo']:not(:has(img))",
        },
        {
            content: "The photo control of the item is visible without any setup",
            trigger: `${row} td[name='photo'] img`,
            run: "click",
        },
        {
            content: "Add the photo",
            trigger: "tr.o_selected_row td[name='photo'] img",
            run: async () => {
                const blob = await (await fetch("/web/static/img/odoo-icon-192x192.png")).blob();
                const transfer = new DataTransfer();
                transfer.items.add(new File([blob], "photo.png", { type: "image/png" }));
                const input = document.querySelector("tr.o_selected_row td[name='photo'] input[type='file']");
                input.files = transfer.files;
                input.dispatchEvent(new Event("change", { bubbles: true }));
            },
        },
        {
            content: "The photo is shown",
            trigger: `${row} td[name='photo'] img[src^='data:']`,
        },
        {
            content: "Finish the item",
            trigger: `${row} button[name='action_done']`,
            run: "click",
        },
        {
            content: "The item is done",
            trigger: `${row}:not(:has(button[name='action_done']))`,
        },
    ],
});
