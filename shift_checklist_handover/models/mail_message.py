# Copyright (C) 2026 Yerevan Digital Co
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html)

from odoo import api, models
from odoo.exceptions import AccessError
from odoo.tools import email_normalize

from .shift_checklist_point import ACTIVE_STATES

CONTENT_FIELDS = {
    "attachment_ids", "author_id", "body", "date", "email_from", "message_type", "model", "res_id",
    "subject", "subtype_id",
}


class MailMessage(models.Model):
    _inherit = "mail.message"

    def _sch_check_shift_log(self):
        """The log of a shift, and everything on a closed shift, is kept as written."""
        if self.env.su or self.env["shift.checklist.point"]._sch_is_manager():
            return
        # sudo: only reads the type of the messages and the state of their shifts.
        self.sudo().fetch(["model", "message_type", "res_id"])
        messages = self.sudo().filtered(lambda message: message.model == "shift.checklist.shift")
        if not messages:
            return
        shifts = self.env["shift.checklist.shift"].sudo().browse(messages.mapped("res_id")).exists()
        running = set(shifts.filtered(lambda shift: shift.state in ACTIVE_STATES).ids)
        if any(message.message_type != "comment" or message.res_id not in running for message in messages):
            raise AccessError(self.env._(
                "The log of a shift and the messages of a closed shift cannot be changed."
            ))

    @api.model_create_multi
    def create(self, vals_list):
        messages = super().create(vals_list)
        if self.env.su or self.env["shift.checklist.point"]._sch_is_manager():
            return messages
        partner = self.env.user.partner_id
        # sudo: only reads who signs the new messages.
        for message in messages.sudo():
            if message.model == "shift.checklist.shift" and (
                message.author_id != partner
                or message.message_type not in ("comment", "user_notification")
                or email_normalize(message.email_from) != email_normalize(partner.email)
            ):
                raise AccessError(self.env._("You can only write messages on a shift in your own name."))
        return messages

    def write(self, vals):
        if vals.keys() & CONTENT_FIELDS:
            self._sch_check_shift_log()
        return super().write(vals)

    def unlink(self):
        self._sch_check_shift_log()
        return super().unlink()
