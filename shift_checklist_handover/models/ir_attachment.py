# Copyright (C) 2026 Yerevan Digital Co
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html)

from odoo import api, models
from odoo.exceptions import AccessError


class IrAttachment(models.Model):
    _inherit = "ir.attachment"

    def _sch_check_checklist_photo(self):
        """Checklist photos only change through the checklist item, which checks its
        status and its shift (the ORM stores them under sudo). Administrators are
        needed for the maintenance of the file storage."""
        if self.env.is_admin() or self.env["shift.checklist.point"]._sch_is_manager():
            return
        # sudo: only reads where the attachments are stored.
        if any(
            attachment.res_model == "shift.checklist.line" and attachment.res_field
            for attachment in self.sudo()
        ):
            raise AccessError(self.env._("Checklist photos can only be changed on the checklist item."))

    @api.model_create_multi
    def create(self, vals_list):
        attachments = super().create(vals_list)
        attachments._sch_check_checklist_photo()
        return attachments

    def write(self, vals):
        self._sch_check_checklist_photo()
        res = super().write(vals)
        if vals.keys() & {"res_model", "res_field", "res_id"}:
            self._sch_check_checklist_photo()
        return res

    def unlink(self):
        self._sch_check_checklist_photo()
        return super().unlink()
