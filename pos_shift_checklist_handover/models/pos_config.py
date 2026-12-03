# Copyright (C) 2026 Yerevan Digital Co
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html)

from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError

SCH_CONFIG_FIELDS = {"sch_point_id", "sch_block_closing"}


class PosConfig(models.Model):
    _inherit = "pos.config"

    sch_point_id = fields.Many2one(
        "shift.checklist.point", string="Shift Checklist Point", check_company=True, copy=False,
        help="Opening this POS links (or starts) a shift of this point; closing it closes the shift.",
    )
    sch_block_closing = fields.Boolean(
        string="Block Closing Until Required Items Are Handled", copy=False,
        help="Ordinary users cannot close the register while required checklist items are neither "
             "done nor skipped, or the required handover note is missing. A shift manager can force "
             "close or cancel the shift.",
    )

    def _sch_check_point_shared(self):
        """Only one register can run the shift of a point, so another register of
        the point could not be linked and would have nothing to check.

        Not a constraint: point_of_sale validates every field when a register is
        opened, and existing settings must not prevent that.
        """
        for config in self.filtered(lambda config: config.active and config.sch_point_id):
            # sudo: the other register may be hidden from the current user.
            others = self.sudo().with_context(active_test=True).search([
                ("sch_point_id", "=", config.sch_point_id.id), ("id", "!=", config.id),
            ])
            if others and (config.sch_block_closing or any(others.mapped("sch_block_closing"))):
                raise ValidationError(self.env._(
                    "The shift point %(point)s blocks the closing of a register, so it can only be used "
                    "by one register. It is also used by %(registers)s.",
                    point=config.sch_point_id.display_name,
                    registers=", ".join(others.mapped("name")),
                ))

    def _sch_check_config_rights(self, vals_list):
        if self.env.su or not any(SCH_CONFIG_FIELDS & set(vals) for vals in vals_list):
            return
        user = self.env.user
        if not (
            user.has_group("point_of_sale.group_pos_manager")
            or user.has_group("shift_checklist_handover.group_shift_checklist_manager")
        ):
            raise AccessError(self.env._(
                "Only Point of Sale administrators or shift managers can change the shift checklist settings."
            ))

    @api.model_create_multi
    def create(self, vals_list):
        self._sch_check_config_rights(vals_list)
        configs = super().create(vals_list)
        configs._sch_check_point_shared()
        return configs

    def write(self, vals):
        self._sch_check_config_rights([vals])
        if not vals.keys() & (SCH_CONFIG_FIELDS | {"active"}):
            return super().write(vals)
        # sudo: only compares the checklist settings before and after.
        before = {config.id: (config.sch_point_id, config.sch_block_closing, config.active) for config in self.sudo()}
        res = super().write(vals)
        for config in self.sudo():
            point, block, active = before[config.id]
            if (
                config.sch_point_id != point
                or (config.sch_block_closing and not block)
                or (config.active and not active)
            ):
                config._sch_check_point_shared()
            if config.sch_point_id != point or config.sch_block_closing != block:
                config._sch_log_settings(point, block)
        return res

    def _sch_log_settings(self, point, block):
        """Log a change of the settings on the open sessions of the register."""
        self.ensure_one()
        sessions = self.env["pos.session"].search([
            ("config_id", "=", self.id), ("state", "!=", "closed"),
        ])
        if not sessions:
            return
        none = self.env._("none")
        states = {True: self.env._("on"), False: self.env._("off")}
        body = self.env._(
            "Shift Checklist settings changed by %(user)s while the register is open. "
            "Shift Point: %(old_point)s -> %(new_point)s. Block closing: %(old_block)s -> %(new_block)s.",
            user=self.env.user.name,
            old_point=point.display_name or none,
            new_point=self.sch_point_id.display_name or none,
            old_block=states[block],
            new_block=states[self.sch_block_closing],
        )
        for session in sessions:
            session.message_post(body=body, author_id=self.env.user.partner_id.id)

    @api.model
    def _sch_demo_link_bakery(self):
        """Demo only: link the demo bakery register to the demo front counter."""
        config = self.env.ref("point_of_sale.pos_config_bakery", raise_if_not_found=False)
        point = self.env.ref("shift_checklist_handover.demo_point_front_counter", raise_if_not_found=False)
        if config and point and config.company_id == point.company_id:
            config.write({"sch_point_id": point.id, "sch_block_closing": True})
