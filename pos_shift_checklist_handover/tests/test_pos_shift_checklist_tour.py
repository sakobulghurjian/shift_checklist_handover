# Copyright (C) 2026 Yerevan Digital Co
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html)

from odoo import Command
from odoo.tests import tagged

from odoo.addons.point_of_sale.tests.test_frontend import TestPointOfSaleHttpCommon


@tagged("post_install", "-at_install")
class TestPosShiftChecklistTour(TestPointOfSaleHttpCommon):

    def test_closing_popup_blocks(self):
        self.env.user.group_ids |= self.env.ref("shift_checklist_handover.group_shift_checklist_manager")
        point = self.env["shift.checklist.point"].create({
            "name": "SCH Tour Counter",
            "require_handover_note": False,
            "require_handover_ack": False,
            "task_ids": [
                Command.create({"name": "SCH tour count drawer", "phase": "opening", "is_required": True}),
                Command.create({"name": "SCH tour lock door", "phase": "closing", "is_required": True}),
            ],
        })
        self.main_pos_config.write({"sch_point_id": point.id, "sch_block_closing": True})
        # All closing items are done: only an opening item blocks the closing.
        shift = self.env["shift.checklist.shift"].create({"point_id": point.id})
        shift.closing_line_ids.action_done()
        self.start_pos_tour("pos_shift_checklist_closing_block")
        session = self.main_pos_config.current_session_id
        self.assertEqual(session.state, "opened", "the register was not closed")
        self.assertEqual(session.sch_shift_id.point_id, point)
        self.assertEqual(session.sch_shift_id, shift)
        self.assertEqual(shift.opening_line_ids.state, "todo")

    def test_no_shift_is_a_warning(self):
        self.env.user.group_ids |= self.env.ref("shift_checklist_handover.group_shift_checklist_manager")
        point = self.env["shift.checklist.point"].create({"name": "SCH Archived Counter"})
        self.main_pos_config.write({"sch_point_id": point.id, "sch_block_closing": True})
        point.active = False
        self.start_pos_tour("pos_shift_checklist_no_shift", login="pos_admin")
        self.assertFalse(self.main_pos_config.current_session_id.sch_shift_id)
