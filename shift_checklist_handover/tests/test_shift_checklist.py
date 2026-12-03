# Copyright (C) 2026 Yerevan Digital Co
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html)

from psycopg2 import IntegrityError

from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import new_test_user, tagged
from odoo.tools import mute_logger

from .common import MANAGER_GROUPS, PHOTO, STAFF_GROUPS, ShiftChecklistCommon


@tagged("post_install", "-at_install")
class TestShiftChecklistWorkflow(ShiftChecklistCommon):

    def test_01_create_copies_active_tasks(self):
        shift = self._new_shift()
        self.assertEqual(shift.state, "draft")
        self.assertTrue(shift.name.startswith("SH/"), shift.name)
        self.assertEqual(shift.opened_by_id, self.staff)
        self.assertTrue(shift.start_at)
        self.assertEqual(
            set(shift.opening_line_ids.mapped("name")), {"Open door", "Count float", "Water plants"},
            "archived tasks are not copied",
        )
        self.assertEqual(set(shift.closing_line_ids.mapped("name")), {"Clean fryer", "Lock door", "Empty bins"})
        float_line = self._line(shift, "Count float")
        self.assertTrue(float_line.is_required and float_line.needs_note and not float_line.needs_photo)
        self.assertEqual(float_line.phase, "opening")
        self.assertEqual(float_line.task_id.name, "Count float")
        fryer = self._line(shift, "Clean fryer")
        self.assertTrue(fryer.needs_photo)
        self.assertTrue(all(line.state == "todo" for line in shift.line_ids))
        self.assertEqual(shift.opening_summary, "0/3")
        # The line keeps its own copy: renaming the task does not change history.
        float_line.task_id.sudo().name = "Count the float"
        self.assertEqual(float_line.name, "Count float")

    def test_02_start_requires_opening_and_ack(self):
        previous = self._run_full_shift(note="<p>Delivery at 7.</p>")
        shift = self._new_shift(self.staff2)
        self.assertEqual(shift.previous_shift_id, previous)
        self.assertTrue(shift.needs_previous_ack)
        self.assertFalse(shift.is_previous_acked)

        with self.assertRaisesRegex(UserError, "Open door"):
            shift.action_start()
        self._line(shift, "Open door").action_done()
        self._line(shift, "Count float").write({"note": "Not counted, safe locked"})
        self._line(shift, "Count float").action_skip()
        with self.assertRaisesRegex(UserError, "I have read it"):
            shift.action_start()
        shift.action_ack_previous()
        self.assertTrue(shift.is_previous_acked)
        shift.action_start()
        self.assertEqual(shift.state, "open")
        self.assertTrue(shift.started_at)
        self.assertEqual(self._line(shift, "Water plants").state, "todo", "optional lines stay to do")
        self.assertEqual(shift.exception_count, 1, "the skipped required item is an exception")

    def test_03_done_and_skip_rules(self):
        shift = self._new_shift()
        float_line = self._line(shift, "Count float")
        with self.assertRaises(ValidationError):
            float_line.action_done()
        fryer = self._line(shift, "Clean fryer")
        with self.assertRaises(ValidationError):
            fryer.action_done()
        door = self._line(shift, "Open door")
        with self.assertRaisesRegex(UserError, "reason"):
            door.action_skip()

        fryer.write({"photo": PHOTO})
        fryer.action_done()
        self.assertEqual(fryer.state, "done")
        self.assertEqual(fryer.done_by_id, self.staff)
        self.assertTrue(fryer.done_at)

        door.write({"note": "Key missing, opened by manager"})
        door.action_skip()
        self.assertEqual(door.state, "skipped")
        self.assertEqual(door.done_by_id, self.staff)

        door.action_reset()
        self.assertEqual(door.state, "todo")
        self.assertFalse(door.done_by_id)
        self.assertFalse(door.done_at)
        with self.assertRaises(UserError):
            door.write({"state": "missed"})

    def test_04_close_rules(self):
        shift = self._new_shift()
        self._do_opening(shift)
        shift.action_start()
        with self.assertRaisesRegex(UserError, "Clean fryer"):
            shift.action_close()
        self._do_closing(shift)
        with self.assertRaisesRegex(UserError, "handover note"):
            shift.action_close()
        shift.write({"handover_note": "<p>Fridge door sticks.</p>"})
        shift.action_close()
        self.assertEqual(shift.state, "closed")
        self.assertEqual(shift.closed_by_id, self.staff)
        self.assertTrue(shift.stop_at)
        self.assertEqual(self._line(shift, "Empty bins").state, "missed")
        self.assertEqual(self._line(shift, "Water plants").state, "missed")
        self.assertEqual(shift.exception_count, 0, "optional missed items are not exceptions")
        self.assertTrue(
            shift.message_ids.filtered(lambda m: "Fridge door sticks." in (m.body or "")),
            "the final handover note is logged in the chatter",
        )
        self.assertEqual(shift.closing_summary, "2/3")

    def test_04b_handover_note_optional(self):
        self.point.require_handover_note = False
        shift = self._new_shift()
        self._do_opening(shift)
        shift.action_start()
        self._do_closing(shift)
        shift.action_close()
        self.assertEqual(shift.state, "closed")

    def test_05_one_running_shift_per_point(self):
        shift = self._new_shift()
        with self.assertRaisesRegex(ValidationError, "already has a shift in progress"):
            self._new_shift(self.staff2)
        shift.with_user(self.manager).action_cancel()
        self.assertEqual(shift.state, "cancel")
        other = self._new_shift(self.staff2)
        self.assertEqual(other.state, "draft")
        self.assertEqual(self.point.open_shift_id, other)

    def test_06_previous_note_and_ack(self):
        first = self._run_full_shift(note="<p>Fryer oil delivery late.</p>")
        self.assertEqual(self.point.last_shift_id, first)
        second = self._new_shift(self.staff2)
        self.assertEqual(second.previous_shift_id, first)
        self.assertIn("Fryer oil delivery late", second.previous_handover_note)

        second.action_ack_previous()
        second.action_ack_previous()
        self.assertEqual(len(second.ack_ids), 1, "acknowledging twice keeps one record")
        ack = second.ack_ids
        self.assertEqual(ack.user_id, self.staff2)
        self.assertEqual(ack.handover_shift_id, first)
        self.assertTrue(ack.ack_at)
        messages = first.message_ids.filtered(lambda m: "Handover note read by" in (m.body or ""))
        self.assertEqual(len(messages), 1)
        self.assertIn(self.staff2.name, messages.body)
        self.assertEqual(messages.author_id, self.staff2.partner_id)

        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"), self.cr.savepoint():
            self.env["shift.checklist.ack"].create({
                "shift_id": second.id, "handover_shift_id": first.id, "user_id": self.staff2.id,
            })
        with self.assertRaises(AccessError):
            self.env["shift.checklist.ack"].with_user(self.staff).create({
                "shift_id": second.id, "handover_shift_id": first.id, "user_id": self.staff2.id,
            })
        with self.assertRaises(ValidationError):
            self.env["shift.checklist.ack"].create({
                "shift_id": second.id, "handover_shift_id": second.id, "user_id": self.manager.id,
            })

        self.assertTrue(first.message_ids.filtered(lambda m: "Shift started" in (m.body or "")))

    def test_07_force_close(self):
        shift = self._new_shift()
        self._line(shift, "Open door").action_done()
        with self.assertRaises(AccessError):
            shift.action_force_close(reason="I want to go home")
        with self.assertRaises(AccessError):
            shift.action_cancel()

        as_manager = shift.with_user(self.manager)
        action = as_manager.action_force_close()
        self.assertEqual(action["res_model"], "shift.checklist.force.close.wizard")
        wizard = self.env["shift.checklist.force.close.wizard"].with_user(self.manager).with_context(
            action["context"]
        ).create({"reason": "Power cut at 15:00"})
        wizard.action_confirm()
        self.assertEqual(shift.state, "closed")
        self.assertEqual(shift.closed_by_id, self.manager)
        self.assertEqual(shift.sudo().force_close_reason, "Power cut at 15:00")
        self.assertEqual(self._line(shift, "Open door").state, "done")
        self.assertEqual(
            set(shift.line_ids.filtered(lambda line: line.state == "missed").mapped("name")),
            {"Count float", "Water plants", "Clean fryer", "Lock door", "Empty bins"},
        )
        self.assertEqual(shift.exception_count, 3)
        self.assertTrue(shift.message_ids.filtered(lambda m: "Power cut at 15:00" in (m.body or "")))


@tagged("post_install", "-at_install")
class TestShiftChecklistAccess(ShiftChecklistCommon):

    def test_08_staff_rights(self):
        point = self.point.with_user(self.staff)
        self.assertEqual(point.name, "SCH Test Counter")
        self.assertTrue(point.task_ids)
        with self.assertRaises(AccessError):
            point.write({"name": "Renamed"})
        with self.assertRaises(AccessError):
            self.env["shift.checklist.task"].with_user(self.staff).create({
                "point_id": self.point.id, "name": "Sneaky", "phase": "opening",
            })
        with self.assertRaises(AccessError):
            self.env["shift.checklist.point"].with_user(self.staff).create({"name": "My own point"})

        shift = self._new_shift()
        with self.assertRaises(AccessError):
            shift.unlink()
        with self.assertRaises(AccessError):
            shift.write({"state": "closed"})
        with self.assertRaises(AccessError):
            shift.write({"opened_by_id": self.staff2.id})
        with self.assertRaises(AccessError):
            shift.write({"force_close_reason": "x"})
        with self.assertRaises(AccessError):
            self._line(shift, "Open door").write({"name": "Renamed"})
        with self.assertRaises(AccessError):
            self._line(shift, "Open door").unlink()
        with self.assertRaises(AccessError):
            self.env["shift.checklist.line"].with_user(self.staff).create({
                "shift_id": shift.id, "name": "Extra", "phase": "opening",
            })
        with self.assertRaises(AccessError):
            self.env["shift.checklist.shift"].with_user(self.staff).create({
                "point_id": self.point.id, "state": "closed",
            })
        shift.write({"handover_note": "<p>Allowed while running</p>"})

        shift.with_user(self.manager).action_force_close(reason="Test")
        with self.assertRaises(UserError):
            shift.write({"handover_note": "<p>Too late</p>"})
        with self.assertRaises(UserError):
            self._line(shift, "Open door").write({"note": "Too late"})
        with self.assertRaises(UserError):
            self._line(shift, "Open door").with_user(self.manager).write({"note": "Too late"})

    def test_08b_point_staff_scope(self):
        # Keep only the points of this test usable, whatever other data exists.
        self.env["shift.checklist.point"].search([("id", "!=", self.point.id)]).action_archive()
        restricted = self.env["shift.checklist.point"].create({
            "name": "SCH Back Office", "user_ids": [Command.set(self.staff2.ids)],
            "task_ids": [Command.create({"name": "Check mail", "phase": "opening"})],
        })
        theirs = self._new_shift(self.staff2, point=restricted)
        self.assertEqual(theirs.state, "draft")
        Shift = self.env["shift.checklist.shift"].with_user(self.staff)
        self.assertFalse(Shift.search([("point_id", "=", restricted.id)]))
        self.assertFalse(self.env["shift.checklist.line"].with_user(self.staff).search([("shift_id", "=", theirs.id)]))
        with self.assertRaises(AccessError):
            theirs.with_user(self.staff).read(["name"])
        with self.assertRaises(AccessError):
            theirs.with_user(self.staff).action_start()
        with self.assertRaises(AccessError):
            self._new_shift(self.staff, point=restricted)
        # The point itself stays readable (staff read all points), but "My Shift" hides it.
        action = Shift.action_my_shift()
        self.assertEqual(action.get("res_model"), "shift.checklist.shift", "one usable point opens its shift")
        own = Shift.browse(action["res_id"])
        self.assertEqual(own.point_id, self.point)
        self.assertEqual(Shift.action_my_shift()["res_id"], own.id, "running shift is reopened, not duplicated")
        # A manager sees everything.
        self.assertIn(theirs, self.env["shift.checklist.shift"].with_user(self.manager).search([]))

    def test_08c_manager_crud(self):
        Point = self.env["shift.checklist.point"].with_user(self.manager)
        point = Point.create({"name": "SCH Manager Point"})
        task = self.env["shift.checklist.task"].with_user(self.manager).create({
            "point_id": point.id, "name": "Task", "phase": "closing",
        })
        task.write({"is_required": True})
        shift = self.env["shift.checklist.shift"].with_user(self.manager).create({"point_id": point.id})
        self.assertEqual(len(shift.line_ids), 1)
        self.assertEqual(shift.opening_progress, 0.0, "no opening items: 0%, not 100%")
        self.assertEqual(shift.opening_summary, "0/0")
        shift.write({"state": "open"})
        shift.line_ids.write({"name": "Renamed by manager"})
        shift.unlink()
        task.unlink()
        point.unlink()
        self.assertFalse(point.exists())


@tagged("post_install", "-at_install")
class TestShiftChecklistMultiCompany(ShiftChecklistCommon):

    def test_09_multi_company(self):
        company_a = self.env.company
        company_b = self.env["res.company"].create({"name": "SCH Company B"})
        point_b = self.env["shift.checklist.point"].create({
            "name": "SCH Point B", "company_id": company_b.id,
            "task_ids": [Command.create({"name": "B task", "phase": "opening"})],
        })
        shift_b = self.env["shift.checklist.shift"].with_company(company_b).create({"point_id": point_b.id})
        self.assertEqual(shift_b.company_id, company_b)
        self.assertEqual(shift_b.line_ids.company_id, company_b)
        self.assertTrue(shift_b.name.startswith("SH/"))
        self.assertTrue(self.env["ir.sequence"].search_count([
            ("code", "=", "shift.checklist.shift"), ("company_id", "=", company_b.id),
        ]), "a sequence is created per company")

        Point = self.env["shift.checklist.point"].with_user(self.manager)
        self.assertNotIn(point_b, Point.search([]))
        with self.assertRaises(AccessError):
            point_b.with_user(self.manager).read(["name"])
        with self.assertRaises(AccessError):
            shift_b.line_ids.with_user(self.manager).read(["name"])

        user_ab = new_test_user(
            self.env, login="sch_ab", groups=MANAGER_GROUPS,
            company_id=company_a.id, company_ids=[Command.set((company_a | company_b).ids)],
        )
        self.assertNotIn(
            point_b,
            self.env["shift.checklist.point"].with_user(user_ab).with_context(allowed_company_ids=company_a.ids).search([]),
            "points of inactive companies are hidden",
        )
        self.assertIn(
            point_b,
            self.env["shift.checklist.point"].with_user(user_ab).with_context(
                allowed_company_ids=(company_a | company_b).ids
            ).search([]),
        )

        shift_a = self._new_shift()
        with self.assertRaises(UserError):
            shift_a.sudo().write({"previous_shift_id": shift_b.id})

        staff_b = new_test_user(
            self.env, login="sch_staff_b", groups=STAFF_GROUPS,
            company_id=company_b.id, company_ids=[Command.set(company_b.ids)],
        )
        with self.assertRaises(AccessError):
            self.env["shift.checklist.shift"].with_user(staff_b).create({"point_id": self.point.id})


@tagged("post_install", "-at_install")
class TestShiftChecklistReport(ShiftChecklistCommon):

    def test_10_report_renders(self):
        shift = self._run_full_shift(note="<p>Freezer making noise.</p>")
        html, _type = self.env["ir.actions.report"].with_user(self.staff)._render_qweb_html(
            "shift_checklist_handover.action_report_shift_checklist", shift.ids,
        )
        html = html.decode()
        self.assertIn(shift.name, html)
        self.assertIn("SCH Test Counter", html)
        for name in ("Open door", "Count float", "Clean fryer", "Lock door", "Empty bins"):
            self.assertIn(name, html)
        self.assertIn("150.00", html, "line notes are printed")
        self.assertIn("Freezer making noise.", html)
        self.assertIn("data:image/png;base64", html, "photos are printed")
        action = shift.action_print()
        self.assertEqual(action["report_name"], "shift_checklist_handover.report_shift_checklist")


@tagged("post_install", "-at_install")
class TestShiftChecklistGuards(ShiftChecklistCommon):
    """Regression tests for the staff write/create allowlists and acknowledgements."""

    def test_staff_cannot_write_computed_or_other_fields(self):
        shift = self._new_shift()
        for vals in (
            {"exception_count": 0},
            {"opening_progress": 100.0},
            {"opening_summary": "3/3"},
            {"closing_progress": 100.0},
            {"name": "SH/FAKE"},
            {"has_previous_note": False},
        ):
            with self.assertRaises(AccessError, msg=vals):
                shift.write(vals)
        shift.write({"handover_note": "<p>ok</p>"})
        shift.with_user(self.manager).action_force_close(reason="Test")
        for vals in ({"closing_summary": "3/3"}, {"handover_note": "<p>late</p>"}, {"exception_count": 0}):
            with self.assertRaises(UserError, msg=vals):
                shift.write(vals)
        # Managers keep full control.
        shift.with_user(self.manager).write({"handover_note": "<p>Corrected by the manager</p>"})

    def test_staff_create_rejects_protected_fields(self):
        Shift = self.env["shift.checklist.shift"].with_user(self.staff)
        for vals in (
            {"name": "SH/FAKE/1"},
            {"exception_count": 5},
            {"started_at": "2026-01-01 08:00:00"},
            {"state": "open"},
            {"previous_shift_id": False},
        ):
            with self.assertRaises(AccessError, msg=vals):
                Shift.create({"point_id": self.point.id, **vals})
        # Empty or malformed no-op x2many values from a client are ignored.
        noop = Shift.create({"point_id": self.point.id, "line_ids": [], "opening_line_ids": [(6, 0)],
                             "closing_line_ids": [(5,)]})
        self.assertEqual(len(noop.line_ids), 6)
        noop.with_user(self.manager).action_cancel()
        shift = Shift.create({"point_id": self.point.id, "state": "draft", "name": "New",
                              "handover_note": "<p>Starting</p>"})
        self.assertTrue(shift.name.startswith("SH/"))

    def test_ack_scope_and_state(self):
        first = self._run_full_shift(note="<p>Note</p>")
        second = self._new_shift(self.staff2)
        restricted = self.env["shift.checklist.point"].create({
            "name": "SCH Restricted", "user_ids": [Command.set(self.staff2.ids)],
        })
        r_first = self.env["shift.checklist.shift"].create({"point_id": restricted.id})
        r_first.write({"handover_note": "<p>Secret</p>"})
        r_first.action_force_close(reason="x")
        r_second = self.env["shift.checklist.shift"].create({"point_id": restricted.id})
        Ack = self.env["shift.checklist.ack"].with_user(self.staff)
        with self.assertRaises(AccessError):
            Ack.create({"shift_id": r_second.id, "handover_shift_id": r_first.id})
        # A closed shift cannot be acknowledged.
        self.env["shift.checklist.shift"].with_user(self.manager).browse(second.id).action_force_close(reason="x")
        with self.assertRaises(UserError):
            Ack.create({"shift_id": second.id, "handover_shift_id": first.id})
        self.assertFalse(second.ack_ids)
