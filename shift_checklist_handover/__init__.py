# Copyright (C) 2026 Yerevan Digital Co
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html)

from . import models
from . import wizard


def uninstall_hook(env):
    """Delete the shifts first: the shift points of the demo data cannot be deleted
    while shifts use them, which would log errors during the uninstallation."""
    env["shift.checklist.shift"].with_context(active_test=False).search([]).unlink()
