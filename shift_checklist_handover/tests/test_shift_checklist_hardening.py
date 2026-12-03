# Copyright (C) 2026 Yerevan Digital Co
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html)

import json

from psycopg2 import IntegrityError

from odoo import Command
from odoo.exceptions import AccessError, UserError
from odoo.service.model import call_kw
from odoo.tests import new_test_user, tagged
from odoo.tools import mute_logger

from .common import PHOTO, ShiftChecklistCommon


@tagged("post_install", "-at_install")
class TestShiftChecklistHardening(ShiftChecklistCommon):
    """Each test replays a way to bypass the checklist as a staff user."""

    def _set_default(self, user, model, field, value):
        # sudo: as stored by the user, possibly before the access rights were tightened.
        self.env["ir.default"].sudo().create({
            "field_id": self.env["ir.model.fields"].sudo()._get(model, field).id,
            "user_id": user.id,
            "json_value": json.dumps(value),
        })

    # N1 -----------------------------------------------------------------

    def test_n1_personal_defaults_do_not_complete_the_checklist(self):
        self._set_default(self.staff, "shift.checklist.line", "state", "done")
        self._set_default(self.staff, "shift.checklist.line", "note", "prefilled")
        self._set_default(self.staff, "shift.checklist.line", "done_by_id", self.staff2.id)
        self.point.task_ids.needs_photo = False
        shift = self._new_shift()
        self.assertEqual(set(shift.line_ids.mapped("state")), {"todo"})
        self.assertFalse(any(shift.line_ids.mapped("note")))
        self.assertFalse(shift.line_ids.done_by_id)

    def test_n1_context_defaults_do_not_complete_the_checklist(self):
        shift = self.env["shift.checklist.shift"].with_user(self.staff).with_context(
            default_note="prefilled", default_photo=PHOTO,
            default_done_by_id=self.staff2.id, default_is_required=False,
        )
        shift = shift.create({"point_id": self.point.id})
        self.assertEqual(shift.state, "draft")
        self.assertEqual(set(shift.line_ids.mapped("state")), {"todo"})
        self.assertFalse(any(shift.line_ids.mapped("note")))
        self.assertFalse(any(shift.line_ids.mapped("photo")))
        self.assertTrue(self._line(shift, "Open door").is_required)

    def test_n1_defaults_on_protected_shift_fields(self):
        self._set_default(self.staff, "shift.checklist.shift", "handover_note", "<p>prefilled</p>")
        self._set_default(self.staff, "shift.checklist.shift", "exception_count", 99)
        shift = self.env["shift.checklist.shift"].with_user(self.staff).with_context(
            default_state="open",
            default_started_at="2026-01-01 08:00:00",
            default_closed_by_id=self.staff2.id,
            default_stop_at="2026-01-01 18:00:00",
            default_opening_summary="3/3",
        ).create({"point_id": self.point.id})
        self.assertEqual(shift.state, "draft")
        self.assertFalse(shift.handover_note)
        self.assertFalse(shift.started_at or shift.stop_at or shift.closed_by_id)
        self.assertEqual(shift.exception_count, 0)
        self.assertEqual(shift.opening_summary, "0/3")
        self.assertEqual(len(shift.line_ids), 6)

    def test_n1_default_point_and_previous_shift_do_not_leak(self):
        restricted = self.env["shift.checklist.point"].create({
            "name": "SCH Secret", "user_ids": [Command.set(self.staff2.ids)],
        })
        secret = self.env["shift.checklist.shift"].create({"point_id": restricted.id})
        secret.handover_note = "<p>Safe code 1234</p>"
        secret.action_force_close(reason="x")
        Shift = self.env["shift.checklist.shift"].with_user(self.staff)
        with self.assertRaises((AccessError, UserError)):
            Shift.with_context(default_point_id=restricted.id).create({})
        with self.assertRaises((AccessError, UserError)):
            Shift.with_context(
                default_point_id=self.point.id, default_previous_shift_id=secret.id,
            ).create({})
        shift = Shift.with_context(default_previous_shift_id=secret.id).create({"point_id": self.point.id})
        self.assertFalse(shift.previous_shift_id)
        # The form may still be opened with a preset point.
        preset = Shift.with_context(default_point_id=self.point.id).default_get(["point_id"])
        self.assertEqual(preset.get("point_id"), self.point.id)

    def test_n1_acknowledge_for_someone_else_by_default(self):
        self._run_full_shift()
        shift = self._new_shift(self.staff2)
        ack = self.env["shift.checklist.ack"].with_user(self.staff).with_context(
            default_user_id=self.staff2.id, default_ack_at="2020-01-01 00:00:00",
        ).create({"shift_id": shift.id, "handover_shift_id": shift.previous_shift_id.id})
        self.assertEqual(ack.user_id, self.staff)
        self.assertGreater(ack.ack_at.year, 2020)

    # N3 -----------------------------------------------------------------

    def _photo_attachment(self, line):
        return self.env["ir.attachment"].sudo().search([
            ("res_model", "=", "shift.checklist.line"), ("res_field", "=", "photo"), ("res_id", "=", line.id),
        ])

    def test_n3_photo_of_done_line_is_protected(self):
        shift = self._new_shift()
        fryer = self._line(shift, "Clean fryer")
        fryer.write({"photo": PHOTO})
        fryer.action_done()
        attachment = self._photo_attachment(fryer).with_user(self.staff)
        self.assertEqual(len(attachment), 1)
        with self.assertRaises(AccessError):
            attachment.write({"raw": b"replaced"})
        with self.assertRaises(AccessError):
            attachment.write({"res_id": 0})
        with self.assertRaises(AccessError):
            attachment.unlink()
        for vals, context in (
            ({"res_model": "shift.checklist.line", "res_field": "photo", "res_id": fryer.id}, {}),
            ({}, {"default_res_model": "shift.checklist.line", "default_res_field": "photo",
                  "default_res_id": fryer.id}),
        ):
            with self.assertRaises(AccessError):
                self.env["ir.attachment"].with_user(self.staff).with_context(**context).create({
                    "name": "photo", "raw": b"second", **vals,
                })
        self.assertTrue(fryer.photo)

    def test_n3_closed_shift_is_readable_but_frozen(self):
        shift = self._run_full_shift()
        fryer = self._line(shift, "Clean fryer")
        attachment = self._photo_attachment(fryer).with_user(self.staff)
        shift.invalidate_recordset()
        self.assertTrue(shift.with_user(self.staff2).read(["name", "handover_note"]))
        self.assertTrue(fryer.with_user(self.staff2).read(["photo"]))
        for record in (shift, fryer):
            self.assertFalse(record.with_user(self.staff).has_access("write"))
        with self.assertRaises(AccessError):
            attachment.write({"raw": b"replaced"})
        with self.assertRaises(AccessError):
            attachment.unlink()

    def test_n3_chatter_on_closed_shift(self):
        shift = self._run_full_shift()
        # Comments stay possible, so people can react to a handover.
        message = shift.with_user(self.staff2).message_post(body="Thanks", message_type="comment")
        self.assertTrue(message)

    # N5 -----------------------------------------------------------------

    def test_n5_close_checks_both_phases(self):
        shift = self._new_shift()
        self._do_opening(shift)
        shift.action_start()
        self._line(shift, "Open door").action_reset()
        self._do_closing(shift)
        shift.write({"handover_note": "<p>x</p>"})
        with self.assertRaisesRegex(UserError, "Open door"):
            shift.action_close()
        self.assertEqual(shift.state, "open")

    # N6 -----------------------------------------------------------------

    def test_n6_done_by_stays_correct(self):
        shift = self._new_shift()
        door = self._line(shift, "Open door")
        door.action_done()
        done_at = door.done_at
        as_other = door.with_user(self.staff2)
        as_other.action_done()
        self.assertEqual(door.done_by_id, self.staff, "pressing Done again changes nothing")
        self.assertEqual(door.done_at, done_at)
        for vals in ({"note": "changed"}, {"photo": PHOTO}, {"state": "skipped", "note": "x"}):
            with self.assertRaises(UserError, msg=vals):
                as_other.write(vals)
        as_other.action_reset()
        as_other.write({"note": "Checked again"})
        as_other.action_done()
        self.assertEqual(door.done_by_id, self.staff2)

    def test_n6_messages_on_closed_shift(self):
        shift = self._new_shift()
        comment = shift.message_post(body="Original", message_type="comment")
        shift.with_user(self.manager).action_force_close(reason="Test")
        log = shift.message_ids.filtered(lambda m: "force closed" in (m.body or ""))[:1]
        with self.assertRaises((AccessError, UserError)):
            shift._message_update_content(comment.with_user(self.staff), body="Edited")
        for message in (comment, log):
            as_staff = message.sudo().with_user(self.staff)
            with self.assertRaises((AccessError, UserError)):
                as_staff.write({"body": "Edited"})
            with self.assertRaises((AccessError, UserError)):
                as_staff.unlink()
        self.assertIn("Original", comment.sudo().body)

    def test_n6_system_messages_on_running_shift(self):
        shift = self._new_shift()
        self._do_opening(shift)
        shift.action_start()
        log = shift.message_ids.filtered(lambda m: "Shift started" in (m.body or ""))
        self.assertTrue(log)
        as_staff = log.sudo().with_user(self.staff)
        with self.assertRaises((AccessError, UserError)):
            as_staff.write({"body": "Edited"})
        with self.assertRaises((AccessError, UserError)):
            as_staff.unlink()

    # Last review ---------------------------------------------------------

    def test_l2_administrator_may_change_photo_attachments(self):
        shift = self._new_shift()
        fryer = self._line(shift, "Clean fryer")
        fryer.write({"photo": PHOTO})
        attachment = self._photo_attachment(fryer)
        admin = new_test_user(self.env, login="sch_admin_only", groups="base.group_user,base.group_system")
        self.assertFalse(admin.has_group("shift_checklist_handover.group_shift_checklist_manager"))
        # force_storage runs with the rights of the administrator.
        attachment.with_user(admin)._sch_check_checklist_photo()
        with self.assertRaises(AccessError):
            attachment.with_user(self.staff)._sch_check_checklist_photo()

    def test_l3_other_values_are_kept_on_a_done_line(self):
        shift = self._new_shift()
        door = self._line(shift, "Open door")
        door.action_done()
        as_manager = door.with_user(self.manager)
        as_manager.write({"state": "done", "name": "Open the door"})
        self.assertEqual(door.name, "Open the door")
        self.assertEqual(door.done_by_id, self.staff)

    def test_l5_forged_author_on_shift_messages(self):
        shift = self._new_shift()
        other = self.staff2.partner_id
        message = shift.message_post(
            body="Forged", author_id=other.id, email_from="boss@example.com", message_type="notification",
        ).sudo()
        self.assertEqual(message.author_id, self.staff.partner_id)
        self.assertNotIn("boss@example.com", message.email_from or "")
        self.assertEqual(message.message_type, "comment")
        Message = self.env["mail.message"].with_user(self.staff)
        for vals in (
            {"author_id": other.id, "message_type": "comment"},
            {"author_id": self.staff.partner_id.id, "message_type": "notification"},
            {"author_id": self.staff.partner_id.id, "message_type": "comment", "email_from": "boss@example.com"},
        ):
            with self.assertRaises(AccessError, msg=vals):
                Message.create({"model": shift._name, "res_id": shift.id, "body": "Forged", **vals})
        # The log written by the workflow itself is unchanged.
        self._do_opening(shift)
        shift.action_start()
        log = shift.sudo().message_ids.filtered(lambda m: "Shift started" in (m.body or ""))
        self.assertEqual((log.author_id, log.message_type), (self.staff.partner_id, "notification"))

    # Pre-release ---------------------------------------------------------

    def test_attachment_create_unique_by_rpc(self):
        """Other apps (such as the Website font upload) call it by RPC."""
        user = new_test_user(self.env, login="sch_plain_user", groups="base.group_user")
        ids = call_kw(
            self.env["ir.attachment"].with_user(user), "create_unique",
            [[{"name": "font.png", "raw": PHOTO, "mimetype": "image/png"}]], {},
        )
        self.assertEqual(len(ids), 1)
        self.assertEqual(self.env["ir.attachment"].browse(ids).name, "font.png")

    def test_deleted_shift_leaves_no_photo(self):
        shift = self._new_shift()
        fryer = self._line(shift, "Clean fryer")
        fryer.write({"photo": PHOTO})
        photo = self._photo_attachment(fryer)
        self.assertEqual(len(photo), 1)
        with self.assertRaises(AccessError):
            shift.unlink()
        self.assertTrue(photo.exists() and fryer.exists())
        shift.with_user(self.manager).action_force_close(reason="Test")
        shift.with_user(self.manager).unlink()
        self.assertFalse(fryer.exists())
        self.assertFalse(photo.exists())

    def test_point_and_task_deletion_keeps_shifts(self):
        shift = self._new_shift()
        fryer = self._line(shift, "Clean fryer")
        fryer.write({"photo": PHOTO})
        photo = self._photo_attachment(fryer)
        fryer.sudo().task_id.unlink()
        self.assertTrue(fryer.exists() and photo.exists())
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"), self.cr.savepoint():
            self.point.unlink()
        self.assertTrue(shift.exists() and photo.exists())
