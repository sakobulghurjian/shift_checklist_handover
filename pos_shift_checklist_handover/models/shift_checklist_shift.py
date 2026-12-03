# Copyright (C) 2026 Yerevan Digital Co
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html)

from odoo import api, fields, models
from odoo.exceptions import UserError

RUNNING_SESSION_STATES = ("opening_control", "opened", "closing_control")


class ShiftChecklistShift(models.Model):
    _inherit = "shift.checklist.shift"

    pos_session_id = fields.Many2one(
        "pos.session", string="POS Session", readonly=True, copy=False, index="btree_not_null",
        check_company=True,
    )
    pos_user_id = fields.Many2one(
        "res.users", string="POS Cashier", readonly=True, copy=False, index="btree_not_null",
        help="User who opened the linked POS session. Set only by the opening of the register.",
    )
    pos_config_id = fields.Many2one(related="pos_session_id.config_id", string="Point of Sale")
    pos_session_name = fields.Char(related="pos_session_id.name", string="POS Session Reference")
    pos_config_name = fields.Char(related="pos_session_id.config_id.name", string="Point of Sale Name")
    currency_id = fields.Many2one("res.currency", compute="_compute_currency_id", store=True)
    sch_cash_opening_captured = fields.Boolean(string="Opening Cash Captured", readonly=True, copy=False)
    sch_cash_opening = fields.Monetary(
        string="Opening Cash", readonly=True, copy=False, currency_field="currency_id",
        help="Cash counted in the drawer when the register was opened.",
    )
    sch_cash_captured = fields.Boolean(string="Cash Count Captured", readonly=True, copy=False)
    sch_cash_expected = fields.Monetary(
        string="Expected Cash", readonly=True, copy=False, currency_field="currency_id",
        help="Cash the POS expected in the drawer when the register was closed.",
    )
    sch_cash_counted = fields.Monetary(
        string="Counted Cash", readonly=True, copy=False, currency_field="currency_id",
        help="Cash counted when the register was closed.",
    )
    sch_cash_difference = fields.Monetary(
        string="Cash Difference", compute="_compute_sch_cash_difference", store=True, readonly=True,
        currency_field="currency_id",
    )

    @api.depends("pos_session_id.currency_id", "company_id.currency_id")
    def _compute_currency_id(self):
        for shift in self:
            shift.currency_id = shift.pos_session_id.currency_id or shift.company_id.currency_id

    @api.depends("sch_cash_expected", "sch_cash_counted")
    def _compute_sch_cash_difference(self):
        for shift in self:
            shift.sch_cash_difference = shift.sch_cash_counted - shift.sch_cash_expected

    @api.model
    def _sch_initial_values(self):
        return super()._sch_initial_values() | {
            "pos_session_id": False,
            "pos_user_id": False,
            "sch_cash_opening_captured": False,
            "sch_cash_opening": 0.0,
            "sch_cash_captured": False,
            "sch_cash_expected": 0.0,
            "sch_cash_counted": 0.0,
        }

    def action_close(self):
        if not self.env.su:
            # sudo: only reads the state of the linked register.
            for shift in self.sudo():
                if shift.pos_session_id.state in RUNNING_SESSION_STATES:
                    raise UserError(self.env._(
                        "This shift is linked to the open register %s and closes together with it. "
                        "Close the register; a shift manager can force close the shift.",
                        shift.pos_config_name,
                    ))
        return super().action_close()

    def _sch_user_allowed(self, user=None):
        """The cashier who opened the linked register may work on the running shift
        even when not assigned to the shift point (they open and close it)."""
        if super()._sch_user_allowed(user):
            return True
        user = user or self.env.user
        shift = self.sudo()
        return bool(
            shift.pos_user_id
            and shift.pos_user_id == user
            and shift.state in ("draft", "open")
            and shift.pos_session_id.state in RUNNING_SESSION_STATES
        )

    def action_view_pos_session(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "res_model": "pos.session",
            "res_id": self.pos_session_id.id,
            "views": [(False, "form")],
            "target": "current",
        }
