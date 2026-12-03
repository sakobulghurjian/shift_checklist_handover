# Copyright (C) 2026 Yerevan Digital Co
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html)

from odoo import Command
from odoo.tests import HttpCase, new_test_user, tagged

from .common import STAFF_GROUPS


@tagged("post_install", "-at_install")
class TestShiftChecklistMobileTour(HttpCase):
    browser_size = "375x667"
    touch_enabled = True

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.staff = new_test_user(cls.env, login="sch_tour_staff", password="sch_tour_staff", groups=STAFF_GROUPS)
        cls.point = cls.env["shift.checklist.point"].create({
            "name": "SCH Tour Point",
            "task_ids": [
                Command.create({"name": "Tour unlock door", "phase": "opening", "is_required": True}),
                Command.create({"name": "Tour count float", "phase": "opening", "needs_note": True}),
            ],
        })
        cls.shift = cls.env["shift.checklist.shift"].with_user(cls.staff).create({"point_id": cls.point.id})

    def test_mobile_kanban_done_button(self):
        self.start_tour(
            f"/odoo/action-shift_checklist_handover.action_shift_checklist_shift/{self.shift.id}",
            "shift_checklist_mobile_done",
            login="sch_tour_staff",
        )
        door = self.shift.line_ids.filtered(lambda line: line.name == "Tour unlock door")
        self.assertEqual(door.state, "done")
        self.assertEqual(door.done_by_id, self.staff)
        float_line = self.shift.line_ids.filtered(lambda line: line.name == "Tour count float")
        self.assertEqual(float_line.state, "done", "Done button of the item dialog")
        self.assertEqual(float_line.note, "Float 150 counted")


@tagged("post_install", "-at_install")
class TestShiftChecklistFormTour(HttpCase):

    def test_staff_creates_shift_from_form(self):
        staff = new_test_user(self.env, login="sch_form_staff", password="sch_form_staff", groups=STAFF_GROUPS)
        point = self.env["shift.checklist.point"].create({
            "name": "SCH Form Point",
            "task_ids": [Command.create({"name": "SCH form task", "phase": "opening"})],
        })
        self.start_tour(
            "/odoo/action-shift_checklist_handover.action_shift_checklist_shift/new",
            "shift_checklist_form_create",
            login="sch_form_staff",
        )
        shift = self.env["shift.checklist.shift"].search([("point_id", "=", point.id)])
        self.assertEqual(len(shift), 1)
        self.assertEqual(shift.opened_by_id, staff)
        self.assertEqual(shift.line_ids.name, "SCH form task")


@tagged("post_install", "-at_install")
class TestShiftChecklistDesktopTour(HttpCase):
    browser_size = "1366x768"

    def test_desktop_photo(self):
        staff = new_test_user(self.env, login="sch_photo_staff", password="sch_photo_staff", groups=STAFF_GROUPS)
        point = self.env["shift.checklist.point"].create({
            "name": "SCH Photo Point",
            "task_ids": [
                Command.create({"name": "SCH photo task", "phase": "opening", "needs_photo": True}),
                Command.create({"name": "SCH plain task", "phase": "opening"}),
            ],
        })
        shift = self.env["shift.checklist.shift"].with_user(staff).create({"point_id": point.id})
        self.start_tour(
            f"/odoo/action-shift_checklist_handover.action_shift_checklist_shift/{shift.id}",
            "shift_checklist_desktop_photo",
            login="sch_photo_staff",
        )
        line = shift.line_ids.filtered("needs_photo")
        self.assertEqual(line.state, "done")
        self.assertTrue(line.photo)
