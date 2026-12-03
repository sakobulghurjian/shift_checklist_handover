/* Copyright (C) 2026 Yerevan Digital Co
 * License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html) */

import { ClosePosPopup } from "@point_of_sale/app/components/popups/closing_popup/closing_popup";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { onWillStart, proxy } from "@odoo/owl";

patch(ClosePosPopup.prototype, {
    setup() {
        super.setup(...arguments);
        this.schState = proxy({ status: null });
        onWillStart(async () => {
            await this.schLoadStatus();
        });
    },

    async schLoadStatus() {
        // A failed call must not block the closing: the server checks again.
        const status = await this.pos.data.silentCall("pos.session", "sch_get_closing_status", [
            this.pos.session.id,
        ]);
        this.schState.status = status || null;
        return this.schState.status;
    },

    schOpenShift() {
        const shiftId = this.schState.status?.shift_id;
        if (shiftId) {
            window.open(`/odoo/shift.checklist.shift/${shiftId}`, "_blank");
        }
    },

    async confirm() {
        const status = await this.schLoadStatus();
        if (status?.blocked && status.message) {
            this.dialog.add(AlertDialog, {
                title: _t("Shift checklist not finished"),
                body: status.message,
            });
            return;
        }
        if (status?.blocked) {
            const items = status.missing.map((name) => `- ${name}`);
            if (status.note_missing) {
                items.push(`- ${_t("Handover note for the next shift")}`);
            }
            this.dialog.add(AlertDialog, {
                title: _t("Shift checklist not finished"),
                body: _t(
                    "Finish these items of shift %(shift)s before closing the register:\n%(items)s",
                    { shift: status.shift_name, items: items.join("\n") }
                ),
                confirmLabel: _t("Open checklist"),
                confirm: () => this.schOpenShift(),
                cancelLabel: _t("Close"),
                cancel: () => {},
            });
            return;
        }
        return await super.confirm(...arguments);
    },
});
