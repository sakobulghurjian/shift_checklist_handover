# Copyright (C) 2026 Yerevan Digital Co
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html)

import logging

from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools.misc import clean_context

_logger = logging.getLogger(__name__)

ACTIVE_STATES = ("draft", "open")


class PosSession(models.Model):
    _inherit = "pos.session"

    sch_shift_id = fields.Many2one(
        "shift.checklist.shift", string="Shift Checklist", readonly=True, copy=False, index="btree_not_null",
        check_company=True,
    )

    # ------------------------------------------------------------------
    # Guards: the link is only set by the opening hook
    # ------------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        vals_list = [dict(vals) for vals in vals_list]
        for vals in vals_list:
            if not self.env.su and vals.get("sch_shift_id"):
                raise AccessError(self.env._("The shift checklist of a POS session is linked automatically."))
            # Explicit value: personal defaults and default_* keys must not set the link.
            if not self.env.su or "sch_shift_id" not in vals:
                vals["sch_shift_id"] = False
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su:
            self._sch_check_session_write(vals)
        closing = self.browse()
        unlinked = self.browse()
        if vals.get("state") == "closed":
            closing = self.filtered(lambda session: session.state != "closed")
            for session in closing:
                if not self.env.su:
                    session._sch_check_closing()
                if session._sch_closing_status()["no_shift"]:
                    unlinked |= session
        res = super().write(vals)
        for session in unlinked:
            session.sudo().message_post(
                body=self.env._("Register closed by %s without a shift checklist.", self.env.user.name),
                author_id=self.env.user.partner_id.id,
            )
        if closing:
            closing._sch_close_shift()
            closing._sch_release_shifts()
        return res

    def _sch_check_session_write(self, vals):
        """Keep a session on its register and in its natural order of states, so
        that the closing check cannot be avoided."""
        if "sch_shift_id" in vals:
            raise AccessError(self.env._("The shift checklist of a POS session is linked automatically."))
        # sudo: only reads the checklist settings of the registers.
        new_config = self.env["pos.config"].sudo().browse(vals.get("config_id") or [])
        for session in self.sudo():
            linked = session.sch_shift_id or session.config_id.sch_point_id
            if "config_id" in vals and session.config_id != new_config and (linked or new_config.sch_point_id):
                raise AccessError(self.env._(
                    "A POS session with a shift checklist cannot be moved to another register."
                ))
            new_state = vals.get("state", session.state)
            if linked and new_state != session.state and (
                session.state == "closed" or new_state == "opening_control"
            ):
                raise AccessError(self.env._("A POS session with a shift checklist cannot be reopened."))

    # ------------------------------------------------------------------
    # Opening: link or start the shift of the configured point
    # ------------------------------------------------------------------

    def _set_opening_control_data(self, cashbox_value: int, notes: str):
        res = super()._set_opening_control_data(cashbox_value, notes)
        self._sch_link_shift()
        return res

    def _sch_link_shift(self):
        """Link the running shift of the POS point to the session, or start one.

        Called while the session is being opened, which is the authorization:
        the cashier may not be assigned to the shift point itself.
        """
        for session in self:
            # sudo: see docstring; only the configured point and its shifts are touched.
            session_su = session.sudo()
            point = session_su.config_id.sch_point_id
            if not point or session_su.sch_shift_id:
                continue
            Shift = self.env["shift.checklist.shift"].sudo().with_context(clean_context(self.env.context))
            shift = Shift.search([("point_id", "=", point.id), ("state", "in", ACTIVE_STATES)], limit=1)
            if shift.pos_session_id and shift.pos_session_id.state != "closed":
                _logger.warning(
                    "Shift %s is already linked to the open POS session %s; session %s is not linked.",
                    shift.name, shift.pos_session_id.name, session.name,
                )
                continue
            if not shift:
                if not point.active:
                    continue
                shift = Shift.create({"point_id": point.id})
            shift.write({
                "pos_session_id": session.id,
                "pos_user_id": session_su.user_id.id or self.env.uid,
                # The opening count is booked as a cash correction, so it is the balance
                # of the statement and not its starting balance.
                "sch_cash_opening_captured": bool(session_su.bank_statement_id),
                "sch_cash_opening": session_su.bank_statement_id.balance_end,
                # A shift kept from an earlier session starts a new cash count.
                "sch_cash_captured": False,
                "sch_cash_expected": 0.0,
                "sch_cash_counted": 0.0,
            })
            session_su.sch_shift_id = shift
            shift.message_post(
                body=Markup(self.env._("Linked to POS session %s.")) % session._get_html_link(),
                author_id=self.env.user.partner_id.id,
            )

    # ------------------------------------------------------------------
    # Closing
    # ------------------------------------------------------------------

    def _sch_linked_shift(self):
        """The linked shift, only if it really belongs to this session and its point."""
        self.ensure_one()
        # sudo: limited to the shift linked to this session.
        session_su = self.sudo()
        shift = session_su.sch_shift_id
        if shift and (shift.pos_session_id != session_su or shift.point_id != session_su.config_id.sch_point_id):
            _logger.warning("Shift %s does not match POS session %s; ignored.", shift.name, self.name)
            return shift.browse()
        return shift

    def _sch_closing_status(self):
        """Checklist status of the linked shift, as shown in the closing popup."""
        self.ensure_one()
        config = self.sudo().config_id
        status = {
            "enabled": False,
            "block_closing": bool(config.sch_block_closing and config.sch_point_id),
            "blocked": False,
            "no_shift": False,
            "message": "",
            "missing": [],
            "missing_count": 0,
            "restricted": False,
            "note_missing": False,
            "shift_id": False,
            "shift_name": "",
            "done": 0,
            "total": 0,
        }
        shift = self._sch_linked_shift()
        if not shift:
            if status["block_closing"]:
                # Blocking was enabled or the point changed after the opening, the
                # point is archived, ...: there is nothing to check, so only a manager
                # can close, and it is logged.
                status.update({
                    "enabled": True,
                    "no_shift": True,
                    "blocked": not self._sch_user_can_override(),
                    "message": self.env._(
                        "There is no running shift linked to this register, so its checklist cannot be "
                        "checked. A Point of Sale administrator or a shift manager can close the register."
                    ),
                })
            return status
        if shift.state not in ACTIVE_STATES:
            # A manager force closed or cancelled the shift: nothing left to check.
            return status
        # Both phases, because a required opening item can block the closing too.
        lines = shift.line_ids
        missing = shift._sch_missing_lines()
        note_missing = shift._sch_handover_note_missing()
        status.update({
            "enabled": True,
            "blocked": status["block_closing"] and bool(missing or note_missing),
            "missing": missing.mapped("name"),
            "missing_count": len(missing),
            "note_missing": note_missing,
            "shift_id": shift.id,
            "shift_name": shift.name,
            "done": len(lines.filtered(lambda line: line.state in ("done", "skipped"))),
            "total": len(lines),
        })
        return status

    def _sch_user_can_override(self):
        user = self.env.user
        return (
            self.env.su
            or user.has_group("point_of_sale.group_pos_manager")
            or user.has_group("shift_checklist_handover.group_shift_checklist_manager")
        )

    def _sch_user_sees_details(self):
        """Whether the current user may see the checklist items of the linked shift."""
        self.ensure_one()
        user = self.env.user
        shift = self._sch_linked_shift()
        return bool(
            self.env.su
            or user.has_group("point_of_sale.group_pos_manager")
            or (shift and shift._sch_user_allowed(user))
        )

    def _sch_restricted_message(self, status):
        values = {"shift": status["shift_name"], "count": status["missing_count"]}
        if not status["missing_count"]:
            text = self.env._(
                "Shift %(shift)s has no handover note yet. Ask the shift manager or the cashier "
                "who opened the register to write it.", **values,
            )
        elif status["note_missing"]:
            text = self.env._(
                "Shift %(shift)s still has %(count)s required item(s) open and no handover note. Ask the shift "
                "manager or the cashier who opened the register to finish the checklist.", **values,
            )
        else:
            text = self.env._(
                "Shift %(shift)s still has %(count)s required item(s) open. Ask the shift "
                "manager or the cashier who opened the register to finish the checklist.", **values,
            )
        return text

    def sch_get_closing_status(self):
        """RPC for the POS closing popup.

        People allowed on the shift (its cashier, its point's staff, managers) get
        the full status. Other POS users of the register only get counts, so the
        popup can explain why closing is refused without showing the checklist.
        """
        self.ensure_one()
        self.check_access("read")
        status = self._sch_closing_status()
        if self._sch_user_sees_details():
            status["restricted"] = False
            return status
        if not self.env.user.has_group("point_of_sale.group_pos_user"):
            raise AccessError(self.env._("You cannot see the shift checklist of this POS session."))
        if status["blocked"] and not status["no_shift"]:
            status["message"] = self._sch_restricted_message(status)
        status.update({"restricted": True, "missing": [], "shift_id": False})
        return status

    def _sch_check_closing(self):
        """Raise when the checklist blocks the closing of this session."""
        self.ensure_one()
        status = self._sch_closing_status()
        if not status["blocked"]:
            return
        if status["no_shift"]:
            raise UserError(status["message"])
        if not self._sch_user_sees_details():
            raise UserError(self._sch_restricted_message(status))
        lines = [f"- {name}" for name in status["missing"]]
        if status["note_missing"]:
            lines.append(self.env._("- Handover note for the next shift"))
        raise UserError(self.env._(
            "Finish the shift checklist %(shift)s before closing the register:\n%(items)s",
            shift=status["shift_name"],
            items="\n".join(lines),
        ))

    def close_session_from_ui(self, payment_method_closing={}):  # noqa: B006 - signature of point_of_sale
        self.ensure_one()
        if self.state != "closed":
            # Before any accounting; the write of the state checks again and closes the shift.
            self._sch_check_closing()
        return super().close_session_from_ui(payment_method_closing)

    def _sch_release_shifts(self):
        """Drop the cashier grant of every shift linked to these closed sessions,
        including shifts that no longer match the register's point."""
        # sudo: pos_user_id is only managed by the POS hooks.
        shifts = self.env["shift.checklist.shift"].sudo().search([
            ("pos_session_id", "in", self.ids), ("pos_user_id", "!=", False),
        ])
        shifts.write({"pos_user_id": False})

    def _handle_cash_statement_entries(self, payment_method_closing={}):  # noqa: B006 - signature of point_of_sale
        if self.bank_statement_id and self._sch_linked_shift():
            # Closing call: remember expected and counted cash on the shift. This is
            # informative only and must never prevent the register from closing.
            try:
                with self.env.cr.savepoint():
                    self._sch_capture_cash(payment_method_closing)
            except Exception:  # noqa: BLE001
                _logger.warning("Could not store the cash count on shift %s.", self.sudo().sch_shift_id.name, exc_info=True)
        return super()._handle_cash_statement_entries(payment_method_closing)

    def _sch_capture_cash(self, payment_method_closing):
        cash_pm = self.config_id._get_cash_payment_method()
        if not cash_pm:
            return
        # Same lookup as point_of_sale's _handle_cash_statement_entries.
        counted = payment_method_closing.get(str(cash_pm.id), 0)
        counted = counted or payment_method_closing.get(cash_pm.id, 0)
        expected = self.bank_statement_id.balance_end
        # sudo: the cashier closing the register stores the count on the linked shift.
        self._sch_linked_shift().write({
            "sch_cash_captured": True,
            "sch_cash_expected": expected,
            "sch_cash_counted": counted,
        })

    def _sch_close_shift(self):
        """Close the linked shift once the session is closed."""
        for session in self:
            # sudo: the user has just closed the session the shift is linked to;
            # _sch_linked_shift only returns a shift of this session and point.
            shift = session._sch_linked_shift().sudo()
            if not shift or shift.state not in ACTIVE_STATES:
                continue
            session_link = session._get_html_link()
            finished = not shift._sch_missing_lines() and not shift._sch_handover_note_missing()
            if finished and shift.state == "open":
                shift.action_close()
                shift.message_post(
                    body=Markup(self.env._("Closed together with POS session %s.")) % session_link,
                    author_id=self.env.user.partner_id.id,
                )
            elif finished:
                shift._sch_close_with_missed(
                    body=Markup(self.env._("Closed together with POS session %s.")) % session_link
                )
            else:
                shift._sch_close_with_missed(
                    body=Markup(self.env._(
                        "Closed automatically with POS session %s before the checklist was finished."
                    )) % session_link
                )
            session.sudo().message_post(
                body=Markup(self.env._("Shift checklist %s closed.")) % shift._get_html_link(),
                author_id=self.env.user.partner_id.id,
            )

    def action_sch_open_shift(self):
        self.ensure_one()
        return self._sch_linked_shift().with_env(self.env)._sch_form_action()
