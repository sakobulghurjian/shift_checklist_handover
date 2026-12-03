# Copyright (C) 2026 Yerevan Digital Co
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html)

import json

from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import new_test_user, tagged

from odoo.addons.point_of_sale.tests.common import TestPoSCommon


@tagged("post_install", "-at_install")
class TestPosShiftChecklistHardening(TestPoSCommon):
    """Each test replays a way to bypass the closing block as a POS user."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.group_ids |= cls.env.ref("shift_checklist_handover.group_shift_checklist_manager")
        cls.point = cls._new_point("SCH Hardening Counter")
        cls.cashier = new_test_user(
            cls.env, login="sch_h_cashier", groups="base.group_user,point_of_sale.group_pos_user",
        )
        cls.pos_manager = new_test_user(
            cls.env, login="sch_h_pos_manager", groups="base.group_user,point_of_sale.group_pos_manager",
        )
        cls.shift_manager = new_test_user(
            cls.env, login="sch_h_shift_manager",
            groups="base.group_user,point_of_sale.group_pos_user,"
                   "shift_checklist_handover.group_shift_checklist_manager",
        )

    @classmethod
    def _new_point(cls, name):
        return cls.env["shift.checklist.point"].create({
            "name": name,
            "require_handover_ack": False,
            "task_ids": [
                Command.create({"name": "SCH open door", "phase": "opening", "is_required": True}),
                Command.create({"name": "SCH count drawer", "phase": "closing", "is_required": True}),
            ],
        })

    def setUp(self):
        super().setUp()
        self.config = self.basic_config
        self.config.write({"sch_point_id": self.point.id, "sch_block_closing": True})

    def _set_default(self, model, field, value):
        # sudo: as stored by the user, possibly before the access rights were tightened.
        self.env["ir.default"].sudo().create({
            "field_id": self.env["ir.model.fields"].sudo()._get(model, field).id,
            "user_id": self.cashier.id,
            "json_value": json.dumps(value),
        })

    def _open(self, user=None):
        user = user or self.cashier
        self.config.with_user(user).open_ui()
        session = self.config.current_session_id
        session.with_user(user).set_opening_control(0, None)
        return session

    def _close(self, session, user):
        return session.with_user(user).close_session_from_ui({self.cash_pm1.id: 0})

    def _finish(self, shift):
        shift.line_ids.action_done()
        shift.handover_note = "<p>Done</p>"

    def _messages(self, record, text):
        return record.sudo().message_ids.filtered(lambda m: text in (m.body or ""))

    # N1 -----------------------------------------------------------------

    def test_n1_default_session_link(self):
        other_shift = self.env["shift.checklist.shift"].create({"point_id": self._new_point("SCH Decoy").id})
        self._set_default("pos.session", "sch_shift_id", other_shift.id)
        session = self._open()
        self.assertEqual(session.sch_shift_id.point_id, self.point)
        self.assertFalse(other_shift.pos_session_id)
        with self.assertRaises(UserError):
            self._close(session, self.cashier)

    def test_n1_defaults_on_opening_hook(self):
        for field, value in (
            ("sch_cash_counted", 500.0), ("sch_cash_captured", True), ("handover_note", "<p>prefilled</p>"),
        ):
            self._set_default("shift.checklist.shift", field, value)
        self._set_default("shift.checklist.line", "state", "done")
        shift = self._open().sch_shift_id
        self.assertFalse(shift.sch_cash_captured)
        self.assertEqual(shift.sch_cash_counted, 0.0)
        self.assertFalse(shift.handover_note)
        self.assertEqual(set(shift.line_ids.mapped("state")), {"todo"})

    def test_n1_context_defaults_on_opening_hook(self):
        self.config.with_user(self.cashier).open_ui()
        session = self.config.current_session_id
        session.with_user(self.cashier).with_context(
            default_state="done", default_handover_note="<p>x</p>",
        ).set_opening_control(0, None)
        shift = session.sch_shift_id
        self.assertTrue(shift)
        self.assertEqual(set(shift.line_ids.mapped("state")), {"todo"})
        self.assertFalse(shift.handover_note)

    def test_n1_defaults_on_pos_fields_of_staff_shift(self):
        session = self._open()
        session.sch_shift_id.action_force_close(reason="x")
        shift = self.env["shift.checklist.shift"].with_user(self.cashier).with_context(
            default_pos_user_id=self.cashier.id, default_pos_session_id=session.id,
            default_sch_cash_counted=5.0, default_sch_cash_expected=5.0, default_sch_cash_captured=True,
        ).create({"point_id": self.point.id}).sudo()
        self.assertFalse(shift.pos_user_id or shift.pos_session_id or shift.sch_cash_captured)
        self.assertEqual((shift.sch_cash_counted, shift.sch_cash_expected), (0.0, 0.0))

    # N2 -----------------------------------------------------------------

    def test_n2_direct_close_is_checked(self):
        session = self._open()
        with self.assertRaisesRegex(UserError, "SCH count drawer"):
            session.with_user(self.cashier).write({"state": "closed"})
        with self.assertRaises(UserError):
            self.config.with_user(self.cashier).write({
                "session_ids": [Command.update(session.id, {"state": "closed"})],
            })
        self.assertEqual(session.state, "opened")
        self._finish(session.sch_shift_id)
        session.with_user(self.cashier).write({"state": "closed"})
        shift = session.sch_shift_id
        self.assertEqual(shift.state, "closed")
        self.assertEqual(len(self._messages(shift, "Closed together")), 1)

    def test_n2_regular_close_runs_side_effects_once(self):
        session = self._open()
        self._finish(session.sch_shift_id)
        self.assertTrue(self._close(session, self.cashier)["status"])
        shift = session.sch_shift_id
        self.assertEqual(shift.state, "closed")
        self.assertEqual(len(self._messages(shift, "Closed together")), 1)
        self.assertEqual(len(self._messages(session, "closed.")), 1)
        self.assertFalse(shift.pos_user_id)

    def test_n2_session_cannot_be_moved_or_reopened(self):
        session = self._open()
        other_config = self.other_currency_config
        for vals in ({"config_id": other_config.id}, {"state": "opening_control"}):
            with self.assertRaises((AccessError, UserError), msg=vals):
                session.with_user(self.cashier).write(vals)
        self._finish(session.sch_shift_id)
        self._close(session, self.cashier)
        for state in ("opened", "closing_control", "opening_control"):
            with self.assertRaises((AccessError, UserError), msg=state):
                session.with_user(self.cashier).write({"state": state})
        self.assertEqual(session.state, "closed")

    def test_n2_unlinked_session_cannot_leave_a_blocked_register(self):
        self.config.with_user(self.cashier).open_ui()
        session = self.config.current_session_id
        session.with_user(self.cashier).write({"state": "opened"})  # skips the opening hook
        with self.assertRaises((AccessError, UserError)):
            session.with_user(self.cashier).write({"config_id": self.other_currency_config.id})
        with self.assertRaises(UserError):
            session.with_user(self.cashier).write({"state": "closed"})

    # N4 -----------------------------------------------------------------

    def test_n4_copy_does_not_share_the_point(self):
        copied = self.config.copy()
        self.assertFalse(copied.sch_point_id)
        self.assertFalse(copied.sch_block_closing)

    def test_n4_blocked_point_used_by_one_register(self):
        other = self.other_currency_config
        with self.assertRaises(ValidationError):
            other.write({"sch_point_id": self.point.id})
        self.config.sch_block_closing = False
        other.write({"sch_point_id": self.point.id})
        with self.assertRaises(ValidationError):
            self.config.sch_block_closing = True

    def _check_unlinked(self, session):
        status = session.with_user(self.cashier).sch_get_closing_status()
        self.assertTrue(status["blocked"])
        self.assertTrue(status["message"])
        with self.assertRaisesRegex(UserError, "no running shift"):
            self._close(session, self.cashier)
        with self.assertRaisesRegex(UserError, "no running shift"):
            session.with_user(self.cashier).write({"state": "closed"})
        self.assertEqual(session.state, "opened")

    def test_n4_block_enabled_mid_session(self):
        self.config.write({"sch_point_id": False, "sch_block_closing": False})
        session = self._open()
        self.config.write({"sch_point_id": self.point.id, "sch_block_closing": True})
        self._check_unlinked(session)
        self.assertFalse(session.with_user(self.pos_manager).sch_get_closing_status()["blocked"])
        self.assertTrue(self._close(session, self.pos_manager)["status"])
        self.assertEqual(len(self._messages(session, "without a shift checklist")), 1)

    def test_n4_archived_point(self):
        self.point.active = False
        session = self._open()
        self.assertFalse(session.sch_shift_id)
        self._check_unlinked(session)
        self.assertTrue(self._close(session, self.shift_manager)["status"])
        self.assertEqual(len(self._messages(session, "without a shift checklist")), 1)

    def test_n4_point_changed_mid_session(self):
        session = self._open()
        old_shift = session.sch_shift_id
        self.config.sch_point_id = self._new_point("SCH Second Counter")
        self._check_unlinked(session)
        self.assertTrue(self._close(session, self.shift_manager)["status"])
        self.assertEqual(old_shift.state, "draft")
        self.assertFalse(old_shift.pos_user_id)
        self.assertEqual(len(self._messages(session, "without a shift checklist")), 1)

    def test_n4_point_removed_mid_session(self):
        session = self._open()
        self.config.sch_point_id = False
        self.assertTrue(self._close(session, self.cashier)["status"])

    # N5 -----------------------------------------------------------------

    def test_n5_no_backend_close_while_register_open(self):
        session = self._open()
        shift = session.sch_shift_id
        self._finish(shift)
        shift.with_user(self.cashier).action_start()
        with self.assertRaisesRegex(UserError, "register"):
            shift.with_user(self.cashier).action_close()
        self.assertEqual(shift.state, "open")
        self.assertTrue(self._close(session, self.cashier)["status"])
        self.assertEqual(shift.state, "closed")

    def test_n5_force_closed_shift_does_not_block_the_register(self):
        session = self._open()
        session.sch_shift_id.with_user(self.shift_manager).action_force_close(reason="Power cut")
        self.assertTrue(self._messages(session.sch_shift_id, "Power cut"))
        self.assertFalse(session.with_user(self.cashier).sch_get_closing_status()["blocked"])
        self.assertTrue(self._close(session, self.cashier)["status"])

    def test_n5_cancelled_shift_does_not_block_the_register(self):
        session = self._open()
        session.sch_shift_id.with_user(self.shift_manager).action_cancel()
        self.assertTrue(self._close(session, self.cashier)["status"])

    # N6 -----------------------------------------------------------------

    def test_n6_note_only_message(self):
        self.point.user_ids = [Command.set(self.env.user.ids)]
        other = new_test_user(
            self.env, login="sch_h_other", groups="base.group_user,point_of_sale.group_pos_user",
        )
        session = self._open()
        session.sch_shift_id.line_ids.action_done()
        with self.assertRaises(UserError) as caught:
            self._close(session, other)
        self.assertNotIn("0 required", str(caught.exception))
        self.assertIn("handover note", str(caught.exception))
        status = session.with_user(other).sch_get_closing_status()
        self.assertTrue(status["restricted"] and status["blocked"])
        self.assertNotIn("0 required", status["message"])

    def test_n6_cashier_row_needs_a_running_session(self):
        self.point.user_ids = [Command.set(self.env.user.ids)]
        session = self._open()
        shift = session.sch_shift_id
        self.assertTrue(shift.with_user(self.cashier).has_access("write"))
        # A shift keeping its cashier without any session grants nothing.
        shift.sudo().pos_session_id = False
        self.assertFalse(shift.with_user(self.cashier).has_access("read"))
        self.assertFalse(shift.line_ids[:1].with_user(self.cashier).has_access("read"))

    # Last review ---------------------------------------------------------

    def _sell(self, session, amount):
        self.pos_session = session
        self.currency = session.currency_id
        self.pricelist = session.config_id.pricelist_id
        product = self.create_product("SCH Cake", self.categ_basic, amount, 1.0)
        self._create_orders([{
            "pos_order_lines_ui_args": [(product, 1)],
            "payments": [(self.cash_pm1, amount)],
            "uuid": self.create_random_uid(),
        }])

    def _cash(self, shift):
        return (
            shift.sch_cash_opening, shift.sch_cash_expected, shift.sch_cash_counted, shift.sch_cash_difference,
        )

    def _cash_session(self, opening, sale, counted):
        self.config.sch_block_closing = False
        self.config.open_ui()
        session = self.config.current_session_id
        session.set_opening_control(opening, None)
        shift = session.sch_shift_id
        self.assertEqual(shift.sch_cash_opening, opening, "stored at the opening")
        if sale:
            self._sell(session, sale)
        session.close_session_from_ui({self.cash_pm1.id: counted})
        return shift

    def test_b_opening_cash_with_float(self):
        shift = self._cash_session(100.0, 50.0, 140.0)
        self.assertEqual(self._cash(shift), (100.0, 150.0, 140.0, -10.0))
        html = self.env["ir.actions.report"]._render_qweb_html(
            "shift_checklist_handover.action_report_shift_checklist", shift.ids,
        )[0].decode()
        block = html[html.index("sch_pos_cash"):]
        for amount in ("100.00", "150.00", "140.00", "10.00"):
            self.assertIn(amount, block)

    def test_b_opening_cash_follows_the_previous_count(self):
        self._cash_session(100.0, 0.0, 100.0)
        # The next cashier counts less than what was left in the drawer.
        shift = self._cash_session(80.0, 50.0, 130.0)
        self.assertEqual(self._cash(shift), (80.0, 130.0, 130.0, 0.0))

    def test_b_opening_cash_zero_float(self):
        shift = self._cash_session(0.0, 50.0, 50.0)
        self.assertEqual(self._cash(shift), (0.0, 50.0, 50.0, 0.0))
        self.assertTrue(shift.sch_cash_opening_captured)

    def test_b_opening_cash_without_cash_method(self):
        self.config.payment_method_ids -= self.cash_pm1
        self.config.sch_block_closing = False
        self.config.open_ui()
        session = self.config.current_session_id
        session.set_opening_control(0, None)
        session.close_session_from_ui({})
        shift = session.sch_shift_id
        self.assertEqual(shift.state, "closed")
        self.assertEqual(self._cash(shift), (0.0, 0.0, 0.0, 0.0))
        self.assertFalse(shift.sch_cash_opening_captured or shift.sch_cash_captured)

    def test_b_opening_cash_is_protected(self):
        for name in ("sch_cash_opening", "sch_cash_opening_captured"):
            with self.assertRaises(AccessError):
                self.env["shift.checklist.shift"].with_user(self.cashier).create({
                    "point_id": self.point.id, name: 5,
                })

    def test_d_counts_match_what_blocks(self):
        session = self._open()
        shift = session.sch_shift_id
        shift.line_ids.filtered(lambda line: line.phase == "closing").action_done()
        shift.handover_note = "<p>x</p>"
        status = session.with_user(self.cashier).sch_get_closing_status()
        self.assertTrue(status["blocked"])
        self.assertEqual(status["missing_count"], 1)
        self.assertEqual((status["done"], status["total"]), (1, 2), "open opening items are counted")

    def test_e_existing_conflict_does_not_block_opening(self):
        other = self.config.copy()
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE pos_config SET sch_point_id = %s, sch_block_closing = true WHERE id = %s",
            (self.point.id, other.id),
        )
        self.env.invalidate_all()
        for config in (self.config, other):
            config.with_user(self.cashier).open_ui()
            self.assertTrue(config.current_session_id)
        # Changing something else still works, changing the setting is refused.
        other.name = "Renamed"
        self.config.write({"sch_block_closing": False})
        with self.assertRaises(ValidationError):
            self.config.write({"sch_block_closing": True})
        other.write({"sch_point_id": False})
        self.config.write({"sch_block_closing": True})

    def test_e_unarchived_register_is_checked(self):
        other = self.config.copy()
        other.active = False
        other.write({"sch_point_id": self.point.id})
        with self.assertRaises(ValidationError):
            other.active = True

    def test_g_setting_changes_while_open_are_logged(self):
        session = self._open()
        self.config.with_user(self.shift_manager).write({"sch_block_closing": False})
        self.assertEqual(len(self._messages(session, "Block closing")), 1)
        self.config.with_user(self.shift_manager).write({"sch_point_id": self._new_point("SCH Third").id})
        self.assertEqual(len(self._messages(session, "SCH Third")), 1)
        self.config.with_user(self.shift_manager).write({"name": "No log", "sch_block_closing": False})
        self.assertEqual(len(self._messages(session, "Shift Checklist settings")), 2)
        author = self._messages(session, "SCH Third").author_id
        self.assertEqual(author, self.shift_manager.partner_id)

    def test_e_archived_register_does_not_conflict(self):
        other = self.config.copy()
        other.write({"active": False, "sch_point_id": self.point.id})
        # Whatever the context of the change, only active registers count.
        self.config.sch_block_closing = False
        self.config.with_context(active_test=False).sch_block_closing = True
        self.assertTrue(self.config.sch_block_closing)
