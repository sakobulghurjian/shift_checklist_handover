# Copyright (C) 2026 Yerevan Digital Co
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html)

from odoo import api, models


class ShiftChecklistDefaultsMixin(models.AbstractModel):
    """Ignore user-controlled default values.

    Any internal user can pass ``default_*`` context keys or store personal
    ``ir.default`` values, and both are applied by ``create``, even under sudo.
    On checklist records they could prefill statuses, notes or links, so only the
    defaults declared on the fields are used, plus the fields listed in
    ``_sch_user_default_fields``.
    """

    _name = "shift.checklist.defaults.mixin"
    _description = "Shift Checklist Protected Defaults"

    @api.model
    def _sch_user_default_fields(self):
        """Fields whose context and personal defaults are honoured."""
        return set()

    @api.model
    def default_get(self, fields):
        allowed = self._sch_user_default_fields()
        defaults = super().default_get([name for name in fields if name in allowed])
        record = self.browse()
        for name in fields:
            field = self._fields.get(name)
            if name not in allowed and field and field.default:
                defaults.update(self._convert_to_write({name: field.default(record)}))
        return defaults
