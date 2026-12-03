# Copyright (C) 2026 Yerevan Digital Co
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html)

from odoo import fields, models


class ShiftChecklistTask(models.Model):
    _name = "shift.checklist.task"
    _description = "Shift Checklist Task"
    _order = "point_id, phase desc, sequence, id"
    _check_company_auto = True

    point_id = fields.Many2one(
        "shift.checklist.point", string="Shift Point", required=True, ondelete="cascade", index=True,
    )
    company_id = fields.Many2one(related="point_id.company_id", store=True, index=True)
    sequence = fields.Integer(default=10)
    name = fields.Char(string="Task", required=True, translate=True)
    description = fields.Text(translate=True, help="Instructions shown to the person doing the task.")
    phase = fields.Selection(
        [("opening", "Opening"), ("closing", "Closing")], required=True, default="opening",
    )
    is_required = fields.Boolean(
        string="Required", default=True,
        help="Required tasks must be done or skipped with a reason before the shift can start or close.",
    )
    needs_note = fields.Boolean(string="Needs Note", help="A note must be entered to mark the task as done.")
    needs_photo = fields.Boolean(string="Needs Photo", help="A photo must be attached to mark the task as done.")
    active = fields.Boolean(default=True)

    def _sch_prepare_line_vals(self):
        """Values copied onto a shift line, so later task changes keep the history."""
        self.ensure_one()
        return {
            "task_id": self.id,
            "name": self.name,
            "description": self.description,
            "phase": self.phase,
            "is_required": self.is_required,
            "needs_note": self.needs_note,
            "needs_photo": self.needs_photo,
            "sequence": self.sequence,
            "state": "todo",
            "note": False,
            "photo": False,
            "done_by_id": False,
            "done_at": False,
        }
