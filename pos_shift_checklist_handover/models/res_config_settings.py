# Copyright (C) 2026 Yerevan Digital Co
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html)

from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    pos_sch_point_id = fields.Many2one(related="pos_config_id.sch_point_id", readonly=False)
    pos_sch_block_closing = fields.Boolean(related="pos_config_id.sch_block_closing", readonly=False)
