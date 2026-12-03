# Copyright (C) 2026 Yerevan Digital Co
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html)

{
    "name": "Shift Checklists & Handover - POS",
    "summary": "Link a POS register to a shift checklist: show its status when closing, "
               "optionally block closing until required items are handled, and keep the "
               "cash count on the shift.",
    "description": """
Shift Checklists & Handover - POS for Odoo 20.0. Uses Community modules only and has
been tested on Odoo 20.0 Community.

Point of Sale add-on of Shift Checklists & Handover; installs automatically
when both are installed. Opening a register linked to a shift point starts or
joins that point's shift. The Closing Register screen shows the checklist
status and, if enabled, ordinary users cannot close the register until required
items are done or skipped with a reason and the required handover note is
written. A shift manager can force close or cancel the shift, and changing the
setting while the register is open is logged on its session. Closing the
register closes the shift and stores the opening, expected and counted cash and
the difference from Odoo's own counts.
""",
    "version": "20.0.1.0.0",
    "category": "Point of Sale",
    "license": "LGPL-3",
    "author": "Yerevan Digital Co",
    "maintainer": "Yerevan Digital Co",
    "website": "https://yerevandigital.com/",
    "support": "info@yerevandigital.com",
    "depends": [
        "shift_checklist_handover",
        "point_of_sale",
    ],
    "data": [
        "security/pos_shift_checklist_security.xml",
        "security/ir.access.csv",
        "views/pos_shift_checklist_views.xml",
    ],
    "demo": [
        "demo/pos_shift_checklist_handover_demo.xml",
    ],
    "assets": {
        "point_of_sale._assets_pos": [
            "pos_shift_checklist_handover/static/src/**/*",
        ],
        "web.assets_tests": [
            "pos_shift_checklist_handover/static/tests/tours/**/*",
        ],
    },
    "images": [
        "static/description/banner.png",
    ],
    "installable": True,
    "application": False,
    "auto_install": True,
}
