# Copyright (C) 2026 Yerevan Digital Co
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html)

from odoo import Command
from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user, tagged

from odoo.addons.point_of_sale.tests.common import TestPoSCommon


@tagged("post_install", "-at_install")
class TestPosShiftChecklist(TestPoSCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # The accounting test user runs the backend side as a shift manager.
        cls.env.user.group_ids |= cls.env.ref("shift_checklist_handover.group_shift_checklist_manager")
        cls.point = cls.env["shift.checklist.point"].create({
            "name": "SCH POS Counter",
            "require_handover_note": True,
            "require_handover_ack": False,
            "task_ids": [
                Command.create({"name": "SCH open door", "phase": "opening", "is_required": True}),
                Command.create({"name": "SCH count drawer", "phase": "closing", "is_required": True}),
                Command.create({"name": "SCH wipe counter", "phase": "closing", "is_required": False}),
            ],
        })

    def setUp(self):
        super().setUp()
        self.config = self.basic_config
        self.config.write({"sch_point_id": self.point.id, "sch_block_closing": False})
        self.croissant = self.create_product("SCH Croissant", self.categ_basic, 100.0, 40.0)

    def _line(self, shift, name):
        return shift.line_ids.filtered(lambda line: line.name == name)

    def _cash_closing(self, amount):
        return {self.cash_pm1.id: amount}

    def test_11_opening_creates_and_links_shift(self):
        session = self.open_new_session()
        shift = session.sch_shift_id
        self.assertTrue(shift)
        self.assertEqual(shift.point_id, self.point)
        self.assertEqual(shift.pos_session_id, session)
        self.assertEqual(shift.pos_config_id, self.config)
        self.assertEqual(shift.state, "draft")
        self.assertEqual(len(shift.line_ids), 3)
        session.close_session_from_ui(self._cash_closing(0))

        # A shift started in the backend before opening the register is reused.
        running = self.env["shift.checklist.shift"].create({"point_id": self.point.id})
        session2 = self.open_new_session()
        self.assertEqual(session2.sch_shift_id, running)
        self.assertEqual(running.pos_session_id, session2)

    def test_12_blocking_closing(self):
        self.config.sch_block_closing = True
        session = self.open_new_session()
        shift = session.sch_shift_id
        self._line(shift, "SCH open door").action_done()
        shift.action_start()

        with self.assertRaisesRegex(UserError, "SCH count drawer"):
            session.close_session_from_ui(self._cash_closing(0))
        self.assertEqual(session.state, "opened")
        self.assertEqual(shift.state, "open")

        self._line(shift, "SCH count drawer").action_done()
        with self.assertRaisesRegex(UserError, "Handover note"):
            session.close_session_from_ui(self._cash_closing(0))
        shift.handover_note = "<p>Drawer key is in the safe.</p>"
        result = session.close_session_from_ui(self._cash_closing(0))
        self.assertTrue(result["status"])
        self.assertEqual(session.state, "closed")
        self.assertEqual(shift.state, "closed")
        self.assertEqual(self._line(shift, "SCH wipe counter").state, "missed")
        self.assertEqual(shift.exception_count, 0)
        self.assertTrue(shift.message_ids.filtered(lambda m: "Closed together with POS session" in (m.body or "")))
        self.assertTrue(session.message_ids.filtered(lambda m: shift.name in (m.body or "")))

    def test_13_not_blocking_closes_with_missed(self):
        session = self.open_new_session()
        shift = session.sch_shift_id
        result = session.close_session_from_ui(self._cash_closing(0))
        self.assertTrue(result["status"])
        self.assertEqual(session.state, "closed")
        self.assertEqual(shift.state, "closed")
        self.assertEqual(set(shift.line_ids.mapped("state")), {"missed"})
        self.assertEqual(shift.exception_count, 2)
        self.assertTrue(shift.message_ids.filtered(lambda m: "before the checklist was finished" in (m.body or "")))

    def test_14_cash_count_on_shift(self):
        session = self.open_new_session(0)
        self._create_orders([{
            "pos_order_lines_ui_args": [(self.croissant, 1)],
            "payments": [(self.cash_pm1, 100.0)],
            "uuid": "00100-010-0001",
        }])
        session.close_session_from_ui(self._cash_closing(95.0))
        shift = session.sch_shift_id
        self.assertTrue(shift.sch_cash_captured)
        self.assertAlmostEqual(shift.sch_cash_expected, 100.0)
        self.assertAlmostEqual(shift.sch_cash_counted, 95.0)
        self.assertAlmostEqual(shift.sch_cash_difference, -5.0)
        correction = session.bank_statement_line_ids.filtered(
            lambda line: "Cash correction" in (line.payment_ref or "")
        )
        self.assertEqual(len(correction), 1)
        self.assertAlmostEqual(correction.amount, shift.sch_cash_difference)
        self.assertEqual(shift.currency_id, session.currency_id)

        html = self.env["ir.actions.report"]._render_qweb_html(
            "shift_checklist_handover.action_report_shift_checklist", shift.ids,
        )[0].decode()
        self.assertIn("sch_pos_cash", html)
        self.assertIn(session.name, html)

    def _open_as(self, user):
        self.config.with_user(user).open_ui()
        session = self.config.current_session_id
        session.with_user(user).set_opening_control(0, None)
        self.pos_session = session
        return session

    def test_15_status_rpc_for_pos_user(self):
        self.config.sch_block_closing = True
        cashier = new_test_user(self.env, login="sch_cashier", groups="base.group_user,point_of_sale.group_pos_user")
        self.assertTrue(cashier.has_group("shift_checklist_handover.group_shift_checklist_user"))
        # The cashier is not assigned to the point: the status still works.
        self.point.user_ids = [Command.set(self.env.user.ids)]
        session = self._open_as(cashier)
        self.assertEqual(session.user_id, cashier)
        status = session.with_user(cashier).sch_get_closing_status()
        self.assertTrue(status["enabled"])
        self.assertTrue(status["blocked"])
        self.assertEqual(status["shift_id"], session.sch_shift_id.id)
        self.assertEqual(set(status["missing"]), {"SCH open door", "SCH count drawer"})
        self.assertTrue(status["note_missing"])
        self.assertEqual((status["done"], status["total"]), (0, 3))

        self.config.sch_block_closing = False
        status = session.with_user(cashier).sch_get_closing_status()
        self.assertFalse(status["blocked"])

    def test_17_status_rpc_needs_rights_on_the_shift(self):
        self.point.user_ids = [Command.set(self.env.user.ids)]
        cashier = new_test_user(self.env, login="sch_cashier_a", groups="base.group_user,point_of_sale.group_pos_user")
        other = new_test_user(self.env, login="sch_cashier_b", groups="base.group_user,point_of_sale.group_pos_user")
        session = self._open_as(cashier)
        self.assertEqual(session.sch_shift_id.pos_user_id, cashier)
        status = session.with_user(other).sch_get_closing_status()
        self.assertTrue(status["restricted"], "other POS users only get counts")
        self.assertEqual(status["missing"], [])
        self.assertFalse(status["shift_id"])
        self.assertEqual(status["missing_count"], 2)
        self.assertFalse(session.with_user(cashier).sch_get_closing_status()["restricted"])
        with self.assertRaises(AccessError):
            session.sch_shift_id.with_user(other).read(["name"])
        # Users without POS rights get nothing.
        plain_staff = new_test_user(
            self.env, login="sch_plain_staff", groups="base.group_user,shift_checklist_handover.group_shift_checklist_user",
        )
        with self.assertRaises(AccessError):
            session.with_user(plain_staff).sch_get_closing_status()

    def test_22_rewritten_session_user_grants_nothing(self):
        """Rewriting pos.session.user_id or state does not give access to its shift."""
        self.config.sch_block_closing = True
        self.point.user_ids = [Command.set(self.env.user.ids)]
        cashier = new_test_user(self.env, login="sch_cashier_f", groups="base.group_user,point_of_sale.group_pos_user")
        intruder = new_test_user(self.env, login="sch_cashier_g", groups="base.group_user,point_of_sale.group_pos_user")
        session = self._open_as(cashier)
        shift = session.sch_shift_id
        session.with_user(intruder).write({"user_id": intruder.id})
        self.assertEqual(session.user_id, intruder)
        for record in (shift, shift.line_ids[:1]):
            with self.assertRaises(AccessError):
                record.with_user(intruder).read(["name"])
            with self.assertRaises(AccessError):
                record.with_user(intruder).write({"note" if record._name == "shift.checklist.line" else "handover_note": "x"})
        self.assertFalse(shift.with_user(intruder)._sch_user_allowed())
        self.assertTrue(session.with_user(intruder).sch_get_closing_status()["restricted"])
        # The real cashier keeps access while the shift runs, and loses it once it is closed,
        # even if the session state is written back to "opened".
        self.assertTrue(shift.with_user(cashier).read(["name"]))
        session.write({"user_id": cashier.id})
        self.config.sch_block_closing = False
        session.close_session_from_ui(self._cash_closing(0))
        self.assertEqual(shift.state, "closed")
        with self.assertRaises(AccessError):
            session.with_user(cashier).write({"state": "opened"})
        session.sudo().write({"state": "opened"})
        with self.assertRaises(AccessError):
            shift.with_user(cashier).read(["name"])
        session.sudo().write({"state": "closed"})

    def test_18_session_link_cannot_be_changed(self):
        cashier = new_test_user(self.env, login="sch_cashier_c", groups="base.group_user,point_of_sale.group_pos_user")
        other_point = self.env["shift.checklist.point"].create({
            "name": "SCH Other Point",
            "task_ids": [Command.create({"name": "Other task", "phase": "closing"})],
        })
        other_shift = self.env["shift.checklist.shift"].create({"point_id": other_point.id})
        self.config.sch_block_closing = True
        session = self._open_as(cashier)
        shift = session.sch_shift_id
        with self.assertRaises(AccessError):
            session.with_user(cashier).write({"sch_shift_id": False})
        with self.assertRaises(AccessError):
            session.with_user(cashier).write({"sch_shift_id": other_shift.id})
        self.assertEqual(session.sch_shift_id, shift)

        # Even a forged link is never closed through the session.
        self.config.sch_block_closing = False
        session.sudo().sch_shift_id = other_shift
        session.close_session_from_ui(self._cash_closing(0))
        self.assertEqual(session.state, "closed")
        self.assertEqual(other_shift.state, "draft", "a shift of another point is not touched")

    def test_19_config_fields_need_manager(self):
        cashier = new_test_user(self.env, login="sch_cashier_d", groups="base.group_user,point_of_sale.group_pos_user")
        self.config.sch_block_closing = True
        with self.assertRaises(AccessError):
            self.config.with_user(cashier).write({"sch_block_closing": False})
        with self.assertRaises(AccessError):
            self.config.with_user(cashier).write({"sch_point_id": False})
        self.assertTrue(self.config.sch_block_closing)
        shift_manager = new_test_user(
            self.env, login="sch_mgr_d",
            groups="base.group_user,point_of_sale.group_pos_user,shift_checklist_handover.group_shift_checklist_manager",
        )
        self.config.with_user(shift_manager).write({"sch_block_closing": False})
        self.assertFalse(self.config.sch_block_closing)

    def test_20_cashier_not_assigned_can_finish_and_close(self):
        """No deadlock: the cashier of the session may work on its shift."""
        self.config.sch_block_closing = True
        self.point.user_ids = [Command.set(self.env.user.ids)]
        cashier = new_test_user(self.env, login="sch_cashier_e", groups="base.group_user,point_of_sale.group_pos_user")
        session = self._open_as(cashier)
        shift = session.sch_shift_id.with_user(cashier)
        self.assertFalse(self.point._sch_user_can_use(cashier))
        self._line(shift, "SCH open door").action_done()
        shift.action_start()
        self._line(shift, "SCH count drawer").action_done()
        shift.write({"handover_note": "<p>All fine</p>"})
        self.assertFalse(session.with_user(cashier).sch_get_closing_status()["blocked"])
        result = session.close_session_from_ui(self._cash_closing(0))
        self.assertTrue(result["status"])
        self.assertEqual(shift.sudo().state, "closed")
        self.assertEqual(shift.sudo().closed_by_id, self.env.user)
        # Once the session is closed, the cashier no longer has access to the shift.
        with self.assertRaises(AccessError):
            shift.read(["name"])

    def test_21_closed_from_opening_with_everything_done(self):
        session = self.open_new_session()
        shift = session.sch_shift_id
        for line in shift.line_ids:
            line.action_done()
        shift.handover_note = "<p>Done before starting</p>"
        session.close_session_from_ui(self._cash_closing(0))
        self.assertEqual(shift.state, "closed")
        bodies = " ".join(shift.message_ids.mapped(lambda m: m.body or ""))
        self.assertIn("Closed together with POS session", bodies)
        self.assertNotIn("before the checklist was finished", bodies)

    def test_16_unconfigured_session(self):
        self.config.sch_point_id = False
        count = self.env["shift.checklist.shift"].search_count([])
        session = self.open_new_session()
        self.assertFalse(session.sch_shift_id)
        self.assertFalse(session.sch_get_closing_status()["enabled"])
        result = session.close_session_from_ui(self._cash_closing(0))
        self.assertTrue(result["status"])
        self.assertEqual(session.state, "closed")
        self.assertEqual(self.env["shift.checklist.shift"].search_count([]), count)

    def test_23_restricted_user_closing_gets_counts_only(self):
        self.config.sch_block_closing = True
        self.point.user_ids = [Command.set(self.env.user.ids)]
        cashier = new_test_user(self.env, login="sch_cashier_h", groups="base.group_user,point_of_sale.group_pos_user")
        other = new_test_user(self.env, login="sch_cashier_i", groups="base.group_user,point_of_sale.group_pos_user")
        session = self._open_as(cashier)
        with self.assertRaises(UserError) as caught:
            session.with_user(other).close_session_from_ui(self._cash_closing(0))
        message = str(caught.exception)
        self.assertIn("2 required item(s) open", message)
        self.assertIn("and no handover note", message)
        self.assertNotIn("SCH count drawer", message)
        self.assertNotIn("SCH open door", message)
        with self.assertRaisesRegex(UserError, "SCH count drawer"):
            session.with_user(cashier).close_session_from_ui(self._cash_closing(0))
        self.assertEqual(session.state, "opened")

    def test_24_point_changed_mid_session_releases_cashier(self):
        self.point.user_ids = [Command.set(self.env.user.ids)]
        cashier = new_test_user(self.env, login="sch_cashier_j", groups="base.group_user,point_of_sale.group_pos_user")
        session = self._open_as(cashier)
        old_shift = session.sch_shift_id
        self.assertTrue(old_shift.with_user(cashier).read(["name"]))
        other_point = self.env["shift.checklist.point"].create({
            "name": "SCH Replacement Point", "user_ids": [Command.set(self.env.user.ids)],
        })
        self.config.sch_point_id = other_point
        session.close_session_from_ui(self._cash_closing(0))
        self.assertEqual(session.state, "closed")
        self.assertFalse(old_shift.pos_user_id)
        self.assertEqual(old_shift.state, "draft", "a shift of another point is not closed")
        self.assertFalse(old_shift.with_user(cashier)._sch_user_allowed())
        with self.assertRaises(AccessError):
            old_shift.with_user(cashier).read(["name"])
        with self.assertRaises(AccessError):
            old_shift.line_ids[:1].with_user(cashier).write({"note": "x"})

    def test_25_staff_cannot_set_pos_fields(self):
        staff = new_test_user(
            self.env, login="sch_staff_pos", groups="base.group_user,shift_checklist_handover.group_shift_checklist_user",
        )
        Shift = self.env["shift.checklist.shift"].with_user(staff)
        for vals in ({"pos_user_id": staff.id}, {"sch_cash_counted": 10.0}, {"pos_session_id": False}):
            with self.assertRaises(AccessError, msg=vals):
                Shift.create({"point_id": self.point.id, **vals})
        shift = Shift.create({"point_id": self.point.id})
        for vals in ({"pos_user_id": staff.id}, {"sch_cash_expected": 1.0}, {"sch_cash_difference": 0.0}):
            with self.assertRaises(AccessError, msg=vals):
                shift.write(vals)
        self.assertFalse(shift.pos_user_id)
