# Copyright (C) 2026 Yerevan Digital Co
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html)

from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools.misc import clean_context

from .shift_checklist_point import ACTIVE_STATES


class ShiftChecklistAck(models.Model):
    _name = "shift.checklist.ack"
    _description = "Handover Note Acknowledgement"
    _order = "ack_at desc, id desc"
    _rec_name = "user_id"
    _inherit = ["shift.checklist.defaults.mixin"]
    _check_company_auto = True

    shift_id = fields.Many2one(
        "shift.checklist.shift", string="Reading Shift", required=True, ondelete="cascade", index=True,
    )
    handover_shift_id = fields.Many2one(
        "shift.checklist.shift", string="Handover From", required=True, ondelete="cascade", index=True,
    )
    user_id = fields.Many2one(
        "res.users", string="Read By", required=True, index=True, default=lambda self: self.env.user,
    )
    ack_at = fields.Datetime(string="Read On", required=True, default=fields.Datetime.now)
    company_id = fields.Many2one(related="shift_id.company_id", store=True, index=True)

    _shift_user_uniq = models.Constraint(
        "unique(shift_id, user_id)",
        "This person has already acknowledged the handover note for this shift.",
    )

    @api.constrains("shift_id", "handover_shift_id")
    def _check_handover_shift(self):
        for ack in self:
            if ack.handover_shift_id != ack.shift_id.previous_shift_id:
                raise ValidationError(self.env._(
                    "An acknowledgement must refer to the previous shift of the same point."
                ))

    @api.model_create_multi
    def create(self, vals_list):
        self = self.with_context(clean_context(self.env.context))  # noqa: PLW0642
        vals_list = [dict(vals) for vals in vals_list]
        if not self.env["shift.checklist.point"]._sch_is_manager():
            for vals in vals_list:
                if vals.get("user_id", self.env.uid) != self.env.uid:
                    raise AccessError(self.env._("You can only acknowledge handover notes for yourself."))
                shift = self.env["shift.checklist.shift"].browse(vals.get("shift_id"))
                shift.check_access("read")
                if shift.state not in ACTIVE_STATES:
                    raise UserError(self.env._("The handover note can only be acknowledged on a running shift."))
                if not shift._sch_user_allowed():
                    raise AccessError(self.env._(
                        "You are not assigned to the shift point %s.", shift.point_id.display_name
                    ))
                vals.update(user_id=self.env.uid, ack_at=fields.Datetime.now())
        acks = super().create(vals_list)
        for ack in acks:
            body = Markup(self.env._("Handover note read by %(user)s at the start of %(shift)s.")) % {
                "user": ack.user_id.name,
                "shift": ack.shift_id._get_html_link(),
            }
            # sudo: the reader may post on the previous (closed) shift only through
            # this acknowledgement, which was created with their own rights above.
            ack.handover_shift_id.sudo().message_post(body=body, author_id=ack.user_id.partner_id.id)
        return acks

    def write(self, vals):
        if not self.env.su and not self.env["shift.checklist.point"]._sch_is_manager():
            raise AccessError(self.env._("Acknowledgements cannot be changed."))
        return super().write(vals)
