# Copyright (C) 2026 Yerevan Digital Co
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html)

from odoo import Command
from odoo.tests import TransactionCase, new_test_user

# 1x1 PNG
PHOTO = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)
STAFF_GROUPS = "base.group_user,shift_checklist_handover.group_shift_checklist_user"
MANAGER_GROUPS = "base.group_user,shift_checklist_handover.group_shift_checklist_manager"


class ShiftChecklistCommon(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.staff = new_test_user(cls.env, login="sch_staff", groups=STAFF_GROUPS)
        cls.staff2 = new_test_user(cls.env, login="sch_staff2", groups=STAFF_GROUPS)
        cls.manager = new_test_user(cls.env, login="sch_manager", groups=MANAGER_GROUPS)
        cls.point = cls.env["shift.checklist.point"].create({
            "name": "SCH Test Counter",
            "point_type": "store",
            "task_ids": [
                Command.create({"name": "Open door", "phase": "opening", "sequence": 1, "is_required": True}),
                Command.create({"name": "Count float", "phase": "opening", "sequence": 2,
                                "is_required": True, "needs_note": True}),
                Command.create({"name": "Water plants", "phase": "opening", "sequence": 3, "is_required": False}),
                Command.create({"name": "Old task", "phase": "opening", "sequence": 4,
                                "is_required": True, "active": False}),
                Command.create({"name": "Clean fryer", "phase": "closing", "sequence": 1,
                                "is_required": True, "needs_photo": True}),
                Command.create({"name": "Lock door", "phase": "closing", "sequence": 2, "is_required": True}),
                Command.create({"name": "Empty bins", "phase": "closing", "sequence": 3, "is_required": False}),
            ],
        })

    def _new_shift(self, user=None, point=None):
        user = user or self.staff
        return self.env["shift.checklist.shift"].with_user(user).create({"point_id": (point or self.point).id})

    @staticmethod
    def _line(shift, name):
        return shift.line_ids.filtered(lambda line: line.name == name)

    def _do_opening(self, shift):
        self._line(shift, "Open door").action_done()
        self._line(shift, "Count float").write({"note": "150.00"})
        self._line(shift, "Count float").action_done()

    def _do_closing(self, shift):
        self._line(shift, "Clean fryer").write({"photo": PHOTO})
        self._line(shift, "Clean fryer").action_done()
        self._line(shift, "Lock door").action_done()

    def _run_full_shift(self, user=None, note="<p>All good, oven 2 is slow.</p>"):
        shift = self._new_shift(user)
        if shift.needs_previous_ack:
            shift.action_ack_previous()
        self._do_opening(shift)
        shift.action_start()
        self._do_closing(shift)
        shift.write({"handover_note": note})
        shift.action_close()
        return shift
