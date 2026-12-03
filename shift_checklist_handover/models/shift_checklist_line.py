# Copyright (C) 2026 Yerevan Digital Co
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html)

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

# Fields staff may change on a checklist line; everything else is copied from the task.
STAFF_WRITABLE_FIELDS = {"state", "note", "photo"}


class ShiftChecklistLine(models.Model):
    _name = "shift.checklist.line"
    _description = "Shift Checklist Item"
    _inherit = ["shift.checklist.defaults.mixin"]
    _order = "shift_id, phase desc, sequence, id"
    _check_company_auto = True

    shift_id = fields.Many2one(
        "shift.checklist.shift", string="Shift", required=True, ondelete="cascade", index=True,
    )
    company_id = fields.Many2one(related="shift_id.company_id", store=True, index=True)
    point_id = fields.Many2one(related="shift_id.point_id", string="Shift Point", store=True, index=True)
    shift_start_at = fields.Datetime(related="shift_id.start_at", string="Shift Date", store=True)
    shift_state = fields.Selection(related="shift_id.state", string="Shift Status")
    task_id = fields.Many2one("shift.checklist.task", string="Source Task", ondelete="set null", index="btree_not_null")
    sequence = fields.Integer(default=10)
    name = fields.Char(string="Task", required=True)
    description = fields.Text()
    phase = fields.Selection([("opening", "Opening"), ("closing", "Closing")], required=True, default="opening")
    is_required = fields.Boolean(string="Required")
    needs_note = fields.Boolean(string="Needs Note")
    needs_photo = fields.Boolean(string="Needs Photo")
    state = fields.Selection(
        [
            ("todo", "To Do"),
            ("done", "Done"),
            ("skipped", "Skipped"),
            ("missed", "Missed"),
        ],
        string="Status", required=True, default="todo", index=True,
    )
    note = fields.Text()
    photo = fields.Image(max_width=1024, max_height=1024, attachment=True)
    done_by_id = fields.Many2one("res.users", string="Done By", readonly=True)
    done_at = fields.Datetime(string="Done On", readonly=True)

    @api.constrains("state", "note", "photo", "needs_note", "needs_photo")
    def _check_completion(self):
        for line in self:
            if line.state == "done":
                if line.needs_note and not (line.note or "").strip():
                    raise ValidationError(self.env._("Enter a note to complete \"%s\".", line.name))
                if line.needs_photo and not line.photo:
                    raise ValidationError(self.env._("Add a photo to complete \"%s\".", line.name))
            elif line.state == "skipped" and not (line.note or "").strip():
                raise ValidationError(self.env._("Enter the reason in the note to skip \"%s\".", line.name))

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env["shift.checklist.point"]._sch_is_manager():
            raise AccessError(self.env._("Checklist items are copied from the tasks of the shift point."))
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su:
            if any(line.shift_id.state in ("closed", "cancel") for line in self):
                raise UserError(self.env._("Items of closed or cancelled shifts cannot be changed."))
            if not self.env["shift.checklist.point"]._sch_is_manager() and set(vals) - STAFF_WRITABLE_FIELDS:
                raise AccessError(self.env._("You can only change the status, note and photo of a checklist item."))
            if vals.get("state") == "missed":
                raise UserError(self.env._("Items are marked as missed automatically when the shift closes."))
            handled = self.filtered(lambda line: line.state in ("done", "skipped"))
            if handled and vals.get("state") != "todo":
                # "Done By" must stay true: the person who changes a handled item has
                # to reset it and do it again.
                if vals.keys() & {"note", "photo"} or any(
                    line.state != vals.get("state", line.state) for line in handled
                ):
                    raise UserError(self.env._(
                        "\"%s\" is already done or skipped. Reset it before changing it.", handled[0].name,
                    ))
                if "state" in vals:
                    # Pressing Done or Skip again keeps who did it and when.
                    others = {name: value for name, value in vals.items() if name != "state"}
                    if others:
                        super(ShiftChecklistLine, handled).write(others)
                    if self - handled:
                        super(ShiftChecklistLine, self - handled).write(self._sch_with_author(vals))
                    return True
        return super().write(self._sch_with_author(vals))

    def _sch_with_author(self, vals):
        """Add who handled the items, and when, to a status change."""
        vals = dict(vals)
        if vals.get("state") in ("done", "skipped"):
            vals.setdefault("done_by_id", self.env.uid)
            vals.setdefault("done_at", fields.Datetime.now())
        elif vals.get("state") == "todo":
            vals.update(done_by_id=False, done_at=False)
        return vals

    def unlink(self):
        if not self.env.su:
            if not self.env["shift.checklist.point"]._sch_is_manager():
                raise AccessError(self.env._("Only shift managers can delete checklist items."))
            if any(line.shift_id.state in ("closed", "cancel") for line in self):
                raise UserError(self.env._("Items of closed or cancelled shifts cannot be deleted."))
        return super().unlink()

    def action_done(self):
        self.write({"state": "done"})
        return True

    def action_skip(self):
        without_reason = self.filtered(lambda line: not (line.note or "").strip())
        if without_reason:
            raise UserError(self.env._(
                "Enter the reason in the note before skipping \"%s\".", without_reason[0].name
            ))
        self.write({"state": "skipped"})
        return True

    def action_reset(self):
        self.write({"state": "todo"})
        return True
