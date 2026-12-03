# Copyright (C) 2026 Yerevan Digital Co
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html)

from dateutil.relativedelta import relativedelta
from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import is_html_empty
from odoo.tools.misc import clean_context

from .shift_checklist_point import ACTIVE_STATES, MANAGER_GROUP

SEQUENCE_CODE = "shift.checklist.shift"


class ShiftChecklistShift(models.Model):
    _name = "shift.checklist.shift"
    _description = "Shift"
    _inherit = ["shift.checklist.defaults.mixin", "mail.thread", "mail.activity.mixin"]
    _order = "start_at desc, id desc"
    _check_company_auto = True
    # Staff can comment on closed shifts, which they can no longer write on.
    _mail_post_access = "read"

    name = fields.Char(string="Reference", required=True, readonly=True, copy=False, default="New", index="trigram")
    point_id = fields.Many2one(
        "shift.checklist.point", string="Shift Point", required=True, index=True,
        tracking=True,
        help="The company of the shift is the company of its point.",
    )
    company_id = fields.Many2one(related="point_id.company_id", store=True, index=True, readonly=True)
    point_type = fields.Selection(related="point_id.point_type")
    state = fields.Selection(
        [
            ("draft", "Opening"),
            ("open", "In Progress"),
            ("closed", "Closed"),
            ("cancel", "Cancelled"),
        ],
        required=True, default="draft", readonly=True, copy=False, index=True, tracking=True,
    )
    opened_by_id = fields.Many2one(
        "res.users", string="Opened By", readonly=True, copy=False, default=lambda self: self.env.user,
    )
    start_at = fields.Datetime(string="Opened On", readonly=True, copy=False, default=fields.Datetime.now)
    started_at = fields.Datetime(string="Started On", readonly=True, copy=False)
    closed_by_id = fields.Many2one("res.users", string="Closed By", readonly=True, copy=False)
    stop_at = fields.Datetime(string="Closed On", readonly=True, copy=False)

    line_ids = fields.One2many("shift.checklist.line", "shift_id", string="Checklist")
    opening_line_ids = fields.One2many(
        "shift.checklist.line", "shift_id", string="Opening Checklist", domain=[("phase", "=", "opening")],
    )
    closing_line_ids = fields.One2many(
        "shift.checklist.line", "shift_id", string="Closing Checklist", domain=[("phase", "=", "closing")],
    )
    opening_progress = fields.Float(compute="_compute_progress", store=True, aggregator="avg")
    closing_progress = fields.Float(compute="_compute_progress", store=True, aggregator="avg")
    opening_summary = fields.Char(compute="_compute_progress", store=True)
    closing_summary = fields.Char(compute="_compute_progress", store=True)
    exception_count = fields.Integer(
        string="Exceptions", compute="_compute_progress", store=True,
        help="Required items that were skipped or missed.",
    )

    handover_note = fields.Html(help="What the next shift needs to know.")
    previous_shift_id = fields.Many2one(
        "shift.checklist.shift", string="Previous Shift", readonly=True, copy=False, index="btree_not_null",
        check_company=True,
    )
    previous_handover_note = fields.Html(
        related="previous_shift_id.handover_note", string="Previous Handover Note", readonly=True,
    )
    ack_ids = fields.One2many("shift.checklist.ack", "shift_id", string="Acknowledgements", readonly=True)
    ack_count = fields.Integer(compute="_compute_ack_info")
    has_previous_note = fields.Boolean(compute="_compute_ack_info")
    needs_previous_ack = fields.Boolean(compute="_compute_ack_info")
    is_previous_acked = fields.Boolean(compute="_compute_ack_info")
    force_close_reason = fields.Text(readonly=True, copy=False, groups=MANAGER_GROUP)

    # ------------------------------------------------------------------
    # Computes and constraints
    # ------------------------------------------------------------------

    @api.depends("line_ids.state", "line_ids.phase", "line_ids.is_required")
    def _compute_progress(self):
        for shift in self:
            for phase in ("opening", "closing"):
                lines = shift.line_ids.filtered(lambda line, phase=phase: line.phase == phase)
                handled = lines.filtered(lambda line: line.state in ("done", "skipped"))
                shift[f"{phase}_progress"] = (100.0 * len(handled) / len(lines)) if lines else 0.0
                shift[f"{phase}_summary"] = f"{len(handled)}/{len(lines)}"
            shift.exception_count = len(shift.line_ids.filtered(
                lambda line: line.is_required and line.state in ("skipped", "missed")
            ))

    @api.depends("ack_ids.user_id", "previous_handover_note", "point_id.require_handover_ack")
    @api.depends_context("uid")
    def _compute_ack_info(self):
        for shift in self:
            shift.ack_count = len(shift.ack_ids)
            shift.has_previous_note = not is_html_empty(shift.previous_handover_note)
            shift.needs_previous_ack = bool(shift.point_id.require_handover_ack and shift.has_previous_note)
            shift.is_previous_acked = self.env.user in shift.ack_ids.user_id

    @api.constrains("point_id", "state")
    def _check_single_active_shift(self):
        active = self.filtered(lambda shift: shift.state in ACTIVE_STATES)
        if not active:
            return
        # sudo: the rule "one running shift per point" must also count shifts the
        # current user cannot read (for example shifts of other companies' users).
        groups = self.sudo()._read_group(
            [("point_id", "in", active.point_id.ids), ("state", "in", ACTIVE_STATES)],
            ["point_id"], ["__count"],
        )
        for point, count in groups:
            if count > 1:
                raise ValidationError(self.env._(
                    "The shift point %(point)s already has a shift in progress. "
                    "Close or cancel it before opening a new one.",
                    point=point.display_name,
                ))

    @api.constrains("point_id", "previous_shift_id")
    def _check_previous_shift(self):
        for shift in self.sudo():
            if shift.previous_shift_id and shift.previous_shift_id.point_id != shift.point_id:
                raise ValidationError(self.env._("The previous shift must belong to the same shift point."))

    # ------------------------------------------------------------------
    # CRUD and guards
    # ------------------------------------------------------------------

    @api.model
    def _sch_user_default_fields(self):
        return super()._sch_user_default_fields() | {"point_id"}

    @api.model
    def _sch_initial_values(self):
        """Explicit start values of the workflow fields (extended by the POS add-on)."""
        return {
            "state": "draft",
            "handover_note": False,
            "started_at": False,
            "closed_by_id": False,
            "stop_at": False,
        }

    @api.model
    def _sch_staff_writable_fields(self):
        """Fields staff may write on a running shift (allowlist).

        Checklist lines are written through the one2many fields; the line model
        enforces its own allowlist. Mail and activity fields are left to the mail
        framework.
        """
        return {"handover_note", "line_ids", "opening_line_ids", "closing_line_ids"} | {
            name for name in self._fields if name.startswith(("message_", "activity_"))
        }

    @api.model
    def _sch_next_name(self, company):
        # sudo: staff cannot read or create ir.sequence records; we only draw a
        # number from (or create) this app's own per-company sequence.
        Sequence = self.env["ir.sequence"].sudo().with_company(company)
        if not Sequence.search_count([("code", "=", SEQUENCE_CODE), ("company_id", "=", company.id)], limit=1):
            Sequence.create({
                "name": self.env._("Shifts (%s)", company.name),
                "code": SEQUENCE_CODE,
                "prefix": "SH/%(year)s/",
                "padding": 5,
                "company_id": company.id,
            })
        return Sequence.next_by_code(SEQUENCE_CODE)

    @api.model_create_multi
    def create(self, vals_list):
        self = self.with_context(clean_context(self.env.context))  # noqa: PLW0642
        vals_list = [dict(vals) for vals in vals_list]
        if not all(vals.get("point_id") for vals in vals_list):
            raise UserError(self.env._("Choose the shift point of the shift."))
        Point = self.env["shift.checklist.point"]
        is_manager = Point._sch_is_manager()
        points = Point.browse(list({vals["point_id"] for vals in vals_list if vals.get("point_id")}))
        if not is_manager:
            allowed = (self._sch_staff_writable_fields() - {"line_ids", "opening_line_ids", "closing_line_ids"}) | {"point_id"}
            for vals in vals_list:
                # Harmless defaults a client may send; the real values are set below.
                if vals.get("state") == "draft":
                    vals.pop("state")
                if vals.get("name") == "New":
                    vals.pop("name")
                vals.pop("opened_by_id", None)
                vals.pop("start_at", None)
                for name in list(vals):
                    field = self._fields.get(name)
                    # Forms send empty x2many values (or a "clear" command) for new records.
                    if field and field.type in ("one2many", "many2many") and all(
                        isinstance(command, (list, tuple)) and command and command[0] in (5, 6)
                        and (command[0] == 5 or len(command) < 3 or not command[2])
                        for command in (vals[name] or [])
                    ):
                        vals.pop(name)
                forbidden = set(vals) - allowed
                if forbidden:
                    raise AccessError(self.env._(
                        "Only shift managers can set %s on a new shift.", ", ".join(sorted(forbidden)),
                    ))
            for point in points:
                if not point._sch_user_can_use():
                    raise AccessError(self.env._(
                        "You are not assigned to the shift point %s.", point.display_name
                    ))

        # sudo: the previous handover note must be found even when the previous
        # shift belongs to someone else; the point access was checked above.
        last_closed = {}
        if points:
            for shift in self.sudo().search(
                [("point_id", "in", points.ids), ("state", "=", "closed")], order="stop_at desc, id desc",
            ):
                last_closed.setdefault(shift.point_id.id, shift.id)

        for vals in vals_list:
            point = Point.browse(vals.get("point_id"))
            if not is_manager:
                vals["opened_by_id"] = self.env.uid
                vals["start_at"] = fields.Datetime.now()
            if vals.get("name", "New") == "New" and point:
                vals["name"] = self._sch_next_name(point.company_id) or "New"
            if "previous_shift_id" not in vals and point:
                vals["previous_shift_id"] = last_closed.get(point.id, False)
            for name, value in self._sch_initial_values().items():
                vals.setdefault(name, value)

        shifts = super().create(vals_list)

        line_vals = [
            {**task._sch_prepare_line_vals(), "shift_id": shift.id}
            for shift in shifts
            for task in shift.point_id.task_ids
        ]
        # sudo: checklist lines are only ever copied from the point's active tasks;
        # staff are not allowed to create lines themselves.
        self.env["shift.checklist.line"].sudo().create(line_vals)
        return shifts

    def write(self, vals):
        if not self.env.su:
            self._sch_check_write(vals)
        return super().write(vals)

    def _sch_check_write(self, vals):
        if self.env["shift.checklist.point"]._sch_is_manager():
            return
        if any(shift.state in ("closed", "cancel") for shift in self):
            raise UserError(self.env._("Closed and cancelled shifts cannot be changed."))
        forbidden = set(vals) - self._sch_staff_writable_fields()
        if forbidden:
            raise AccessError(self.env._(
                "Only shift managers can change %s. Use the shift buttons instead.",
                ", ".join(sorted(self._fields[name].string for name in forbidden if name in self._fields)),
            ))

    def unlink(self):
        if not self.env.su and not self.env["shift.checklist.point"]._sch_is_manager():
            raise AccessError(self.env._("Only shift managers can delete shifts."))
        self.check_access("unlink")
        # sudo: closed items cannot be deleted directly. Not left to the database
        # cascade, which would keep their photos.
        self.sudo().line_ids.unlink()
        return super().unlink()

    def message_post(self, **kwargs):
        if not self.env.su and not self.env["shift.checklist.point"]._sch_is_manager():
            # Only the workflow writes the log; people comment in their own name.
            kwargs.pop("email_from", None)
            kwargs.update(author_id=self.env.user.partner_id.id, message_type="comment")
        return super().message_post(**kwargs)

    def _check_can_update_message_content(self, messages):
        super()._check_can_update_message_content(messages)
        if (
            not self.env["shift.checklist.point"]._sch_is_manager()
            and any(shift.state not in ACTIVE_STATES for shift in self)
        ):
            raise UserError(self.env._("The log of a shift and the messages of a closed shift cannot be changed."))

    def copy(self, default=None):
        raise UserError(self.env._("Shifts cannot be duplicated. Start a new shift instead."))

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _sch_all_lines(self):
        """All checklist lines of the shift, whatever the reader may see.

        Callers must check access to the shift first.
        """
        # sudo: workflow checks must see every line of the shift.
        return self.sudo().line_ids.with_env(self.env)

    def _sch_check_can_operate(self):
        """Raise unless the current user may run the workflow of these shifts."""
        if self.env.su:
            # Integrations (POS add-on) run the workflow after their own checks.
            return
        self.check_access("write")
        for shift in self:
            if not shift._sch_user_allowed():
                raise AccessError(self.env._(
                    "You are not assigned to the shift point %s.", shift.point_id.display_name
                ))

    def _sch_user_allowed(self, user=None):
        """Whether ``user`` may work on this shift (extended by the POS add-on)."""
        self.ensure_one()
        # sudo: only reads the point's staff list; access to the shift is checked by callers.
        return self.sudo().point_id._sch_user_can_use(user or self.env.user)

    def _sch_check_manager(self):
        if not self.env["shift.checklist.point"]._sch_is_manager():
            raise AccessError(self.env._("Only shift managers can do this."))

    def _sch_missing_lines(self, phases=("opening", "closing")):
        """Required lines of the given phases that are still to do."""
        return self._sch_all_lines().filtered(
            lambda line: line.phase in phases and line.is_required and line.state == "todo"
        )

    def _sch_handover_note_missing(self):
        self.ensure_one()
        return bool(self.point_id.require_handover_note and is_html_empty(self.handover_note))

    def _sch_is_acked_by(self, user):
        self.ensure_one()
        # sudo: acknowledgements are checked by the workflow after the access check.
        return bool(self.sudo().ack_ids.filtered(lambda ack: ack.user_id == user))

    @staticmethod
    def _sch_format_lines(lines):
        return "\n".join(f"- {line.name}" for line in lines)

    def _sch_form_action(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "res_model": "shift.checklist.shift",
            "res_id": self.id,
            "views": [(False, "form")],
            "target": "current",
        }

    def _sch_close_with_missed(self, body=None):
        """Mark every open line as missed and close the shift (workflow only)."""
        now = fields.Datetime.now()
        for shift in self:
            todo = shift._sch_all_lines().filtered(lambda line: line.state == "todo")
            # sudo: the workflow closes the shift; staff cannot set lines to "missed".
            todo.sudo().write({"state": "missed"})
            shift.sudo().write({
                "state": "closed",
                "closed_by_id": self.env.uid,
                "stop_at": now,
            })
            message = body or self.env._("Shift closed.")
            if todo:
                message = Markup("%s<br/>%s<ul>%s</ul>") % (
                    message,
                    self.env._("Marked as missed:"),
                    Markup().join(Markup("<li>%s</li>") % line.name for line in todo),
                )
            if not is_html_empty(shift.handover_note):
                # Html fields cannot be tracked: keep the final note in the chatter.
                message = Markup("%s<br/><strong>%s</strong>%s") % (
                    message, self.env._("Handover note:"), shift.handover_note,
                )
            shift.sudo().message_post(body=message, author_id=self.env.user.partner_id.id)

    # ------------------------------------------------------------------
    # Workflow
    # ------------------------------------------------------------------

    def action_start(self):
        self._sch_check_can_operate()
        for shift in self:
            if shift.state != "draft":
                raise UserError(self.env._("Only shifts in the opening stage can be started."))
            missing = shift._sch_missing_lines(("opening",))
            if missing:
                raise UserError(self.env._(
                    "Finish or skip these required opening tasks first:\n%s", self._sch_format_lines(missing),
                ))
            if shift.needs_previous_ack and not shift._sch_is_acked_by(self.env.user):
                raise UserError(self.env._(
                    "Read the handover note of the previous shift and click \"I have read it\" first."
                ))
        # sudo: the state change is the workflow itself, done after the checks above.
        self.sudo().write({"state": "open", "started_at": fields.Datetime.now()})
        for shift in self:
            shift.sudo().message_post(body=self.env._("Shift started."), author_id=self.env.user.partner_id.id)
        return True

    def action_close(self):
        self._sch_check_can_operate()
        for shift in self:
            if shift.state != "open":
                raise UserError(self.env._("Only shifts in progress can be closed."))
            # Opening items may have been reset after the start.
            missing = shift._sch_missing_lines()
            if missing:
                raise UserError(self.env._(
                    "Finish or skip these required tasks first:\n%s", self._sch_format_lines(missing),
                ))
            if shift._sch_handover_note_missing():
                raise UserError(self.env._("Write a handover note for the next shift before closing."))
        self._sch_close_with_missed()
        return True

    def action_force_close(self, reason=False):
        self._sch_check_manager()
        if any(shift.state not in ACTIVE_STATES for shift in self):
            raise UserError(self.env._("Only shifts in the opening stage or in progress can be force closed."))
        if not reason:
            return {
                "type": "ir.actions.act_window",
                "name": self.env._("Force Close Shift"),
                "res_model": "shift.checklist.force.close.wizard",
                "views": [(False, "form")],
                "target": "new",
                "context": {"default_shift_ids": self.ids},
            }
        self.write({"force_close_reason": reason})
        self._sch_close_with_missed(
            body=Markup("%s<br/>%s") % (self.env._("Shift force closed. Reason:"), reason)
        )
        return True

    def action_cancel(self):
        self._sch_check_manager()
        if any(shift.state not in ACTIVE_STATES for shift in self):
            raise UserError(self.env._("Only shifts in the opening stage or in progress can be cancelled."))
        self.write({"state": "cancel", "closed_by_id": self.env.uid, "stop_at": fields.Datetime.now()})
        return True

    def action_ack_previous(self):
        self.ensure_one()
        self.check_access("read")
        if self.state not in ACTIVE_STATES:
            raise UserError(self.env._("The handover note can only be acknowledged on a running shift."))
        if not self.previous_shift_id or is_html_empty(self.previous_handover_note):
            raise UserError(self.env._("There is no handover note to acknowledge."))
        if not self._sch_is_acked_by(self.env.user):
            self.env["shift.checklist.ack"].create({
                "shift_id": self.id,
                "handover_shift_id": self.previous_shift_id.id,
                "user_id": self.env.uid,
            })
        return True

    def action_print(self):
        return self.env.ref("shift_checklist_handover.action_report_shift_checklist").report_action(self)

    @api.model
    def action_my_shift(self):
        """Open the shift the current user should work on (menu "My Shift")."""
        Point = self.env["shift.checklist.point"]
        points = Point.search(Point._sch_usable_domain())
        if len(points) == 1:
            return points.action_open_or_start_shift()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "shift_checklist_handover.action_shift_checklist_point_my"
        )
        if not points:
            action["help"] = Markup("<p class='o_view_nocontent_smiling_face'>%s</p><p>%s</p>") % (
                self.env._("No shift point yet"),
                self.env._("Ask your manager to create a shift point and add you to its staff."),
            )
        return action

    # ------------------------------------------------------------------
    # Demo data
    # ------------------------------------------------------------------

    @api.model
    def _sch_demo_play(self, shift_id, plan):
        """Run the real workflow on a demo shift as a demo user, then move its
        timestamps into the past. Only called from the demo data file."""
        shift = self.browse(shift_id)
        Message = self.env["mail.message"].sudo()
        last_message_id = Message.search([], order="id desc", limit=1).id
        user = self.env.ref(plan["user"])
        as_user = shift.with_user(user)
        if plan.get("ack"):
            as_user.action_ack_previous()
        for task_xmlid, (state, note) in plan.get("lines", {}).items():
            task = self.env.ref(task_xmlid)
            line = as_user.line_ids.filtered(lambda line, task=task: line.task_id == task)
            if note:
                line.write({"note": note})
            if state == "done":
                line.action_done()
            elif state == "skipped":
                line.action_skip()
        if plan.get("start"):
            as_user.action_start()
        if plan.get("handover_note"):
            as_user.write({"handover_note": plan["handover_note"]})
        self.env.flush_all()
        self.env.cr.precommit.run()
        closing_message_id = Message.search([], order="id desc", limit=1).id
        if plan.get("close"):
            as_user.action_close()
        if plan.get("cancel"):
            shift.with_user(self.env.ref(plan["cancel"])).action_cancel()

        start = fields.Datetime.now() - relativedelta(hours=plan.get("hours_ago", 0))
        values = {"start_at": start}
        if shift.started_at:
            values["started_at"] = start + relativedelta(minutes=25)
        if shift.stop_at:
            values["stop_at"] = start + relativedelta(hours=plan.get("duration", 9))
        shift.sudo().write(values)
        for index, line in enumerate(shift.sudo().line_ids.filtered("done_at")):
            offset = relativedelta(minutes=5 * (index + 1))
            if line.phase == "closing" and shift.stop_at:
                line.done_at = shift.stop_at - relativedelta(minutes=60) + offset
            else:
                line.done_at = start + offset
        shift.sudo().ack_ids.write({"ack_at": start + relativedelta(minutes=2)})
        # Date the chatter messages of this run like the shift itself.
        # Tracking messages are only generated by the pre-commit hooks.
        self.env.flush_all()
        self.env.cr.precommit.run()
        messages = Message.search([
            ("model", "=", self._name),
            "|", ("res_id", "=", shift.id), ("id", ">", last_message_id),
        ], order="id")
        for index, message in enumerate(messages):
            if message.res_id != shift.id:  # acknowledgement logged on the previous shift
                message.date = start + relativedelta(minutes=2)
            elif shift.stop_at and message.id > closing_message_id:
                message.date = shift.stop_at
            else:
                message.date = start + relativedelta(minutes=index)
        return True
