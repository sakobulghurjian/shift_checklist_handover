# Copyright (C) 2026 Yerevan Digital Co
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html)

from odoo import fields, models


class ShiftChecklistForceCloseWizard(models.TransientModel):
    _name = "shift.checklist.force.close.wizard"
    _description = "Force Close Shift"

    shift_ids = fields.Many2many("shift.checklist.shift", string="Shifts", required=True)
    reason = fields.Text(required=True, help="Why the shift is closed without finishing the checklist.")

    def action_confirm(self):
        self.ensure_one()
        self.shift_ids.action_force_close(reason=self.reason)
        return {"type": "ir.actions.act_window_close"}
