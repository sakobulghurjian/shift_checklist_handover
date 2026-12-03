# Copyright (C) 2026 Yerevan Digital Co
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html)

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

MANAGER_GROUP = "shift_checklist_handover.group_shift_checklist_manager"
ACTIVE_STATES = ("draft", "open")


class ShiftChecklistPoint(models.Model):
    _name = "shift.checklist.point"
    _description = "Shift Point"
    _inherit = ["mail.thread"]
    _order = "sequence, name, id"
    _check_company_auto = True

    name = fields.Char(required=True, translate=True, tracking=True)
    active = fields.Boolean(default=True, tracking=True)
    sequence = fields.Integer(default=10)
    company_id = fields.Many2one(
        "res.company", required=True, index=True, default=lambda self: self.env.company,
    )
    point_type = fields.Selection(
        [
            ("store", "Store"),
            ("kitchen", "Kitchen"),
            ("front_desk", "Front Desk"),
            ("warehouse", "Warehouse"),
            ("other", "Other"),
        ],
        string="Type", required=True, default="store", tracking=True,
    )
    user_ids = fields.Many2many(
        "res.users", "shift_checklist_point_user_rel", "point_id", "user_id",
        string="Staff",
        domain=[("share", "=", False)],
        help="People who work shifts at this point. Leave empty to let all Shift Checklists staff use it.",
    )
    manager_id = fields.Many2one(
        "res.users", string="Responsible Manager", domain=[("share", "=", False)], tracking=True,
    )
    task_ids = fields.One2many("shift.checklist.task", "point_id", string="Tasks")
    opening_task_ids = fields.One2many(
        "shift.checklist.task", "point_id", string="Opening Tasks", domain=[("phase", "=", "opening")],
    )
    closing_task_ids = fields.One2many(
        "shift.checklist.task", "point_id", string="Closing Tasks", domain=[("phase", "=", "closing")],
    )
    shift_ids = fields.One2many("shift.checklist.shift", "point_id", string="Shifts")
    require_handover_note = fields.Boolean(
        default=True,
        help="A handover note for the next shift is required to close a shift.",
    )
    require_handover_ack = fields.Boolean(
        string="Require Handover Acknowledgement", default=True,
        help="The person starting a shift must confirm they have read the previous handover note.",
    )
    last_shift_id = fields.Many2one(
        "shift.checklist.shift", string="Last Closed Shift", compute="_compute_shift_info",
    )
    open_shift_id = fields.Many2one(
        "shift.checklist.shift", string="Current Shift", compute="_compute_shift_info",
    )
    shift_count = fields.Integer(compute="_compute_shift_info")
    task_count = fields.Integer(compute="_compute_task_count")

    @api.depends("shift_ids.state", "shift_ids.stop_at")
    def _compute_shift_info(self):
        points = self.filtered("id")
        Shift = self.env["shift.checklist.shift"]
        open_by_point = {}
        closed_by_point = {}
        counts = {}
        if points.ids:
            for shift in Shift.search(
                [("point_id", "in", points.ids), ("state", "in", ACTIVE_STATES)], order="id desc",
            ):
                open_by_point.setdefault(shift.point_id.id, shift)
            for shift in Shift.search(
                [("point_id", "in", points.ids), ("state", "=", "closed")], order="stop_at desc, id desc",
            ):
                closed_by_point.setdefault(shift.point_id.id, shift)
            counts = {
                point.id: count
                for point, count in Shift._read_group(
                    [("point_id", "in", points.ids)], ["point_id"], ["__count"],
                )
            }
        for point in self:
            point.open_shift_id = open_by_point.get(point.id, Shift)
            point.last_shift_id = closed_by_point.get(point.id, Shift)
            point.shift_count = counts.get(point.id, 0)

    @api.depends("task_ids")
    def _compute_task_count(self):
        for point in self:
            point.task_count = len(point.task_ids)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @api.model
    def _sch_is_manager(self):
        return self.env.su or self.env.user.has_group(MANAGER_GROUP)

    def _sch_user_can_use(self, user=None):
        """Return True when ``user`` may run shifts at this point."""
        self.ensure_one()
        user = user or self.env.user
        if user.has_group(MANAGER_GROUP):
            return True
        return not self.user_ids or user in self.user_ids

    @api.model
    def _sch_usable_domain(self):
        return ["|", ("user_ids", "=", False), ("user_ids", "in", [self.env.uid])]

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def action_open_or_start_shift(self):
        """Open the current shift of the point, or start a new one."""
        self.ensure_one()
        if not self._sch_user_can_use():
            raise AccessError(self.env._("You are not assigned to the shift point %s.", self.display_name))
        shift = self.open_shift_id
        if not shift:
            if not self.active:
                raise UserError(self.env._("The shift point %s is archived.", self.display_name))
            shift = self.env["shift.checklist.shift"].create({"point_id": self.id})
        return shift._sch_form_action()

    def action_view_shifts(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "shift_checklist_handover.action_shift_checklist_shift"
        )
        action["domain"] = [("point_id", "=", self.id)]
        action["context"] = {"default_point_id": self.id}
        return action
