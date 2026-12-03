# Copyright (C) 2026 Yerevan Digital Co
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html)

{
    "name": "Shift Checklists & Handover",
    "summary": "Free opening and closing checklists with shift handover notes for any team "
               "(store, kitchen, front desk, warehouse). Optional POS add-on can block "
               "closing the register until required items are done or skipped with a reason.",
    "description": """
Shift Checklists & Handover for Odoo 20.0. Uses Community modules only and has been
tested on Odoo 20.0 Community.

Opening and closing checklists with shift handover notes for any team: store,
kitchen, front desk or warehouse. Staff mark tasks done or skip them with a
reason, add notes and photos, and, when the shift point requires it, confirm they
have read the previous shift's handover note. Managers review skipped and missed
items in Exceptions, force close or cancel shifts and print a PDF shift report.
Multi-company, with Staff and Manager access rights.

The free add-on pos_shift_checklist_handover installs automatically with Point
of Sale and can block ordinary users from closing a register until required
items are done or skipped with a reason.
""",
    "version": "20.0.1.0.0",
    "category": "Productivity",
    "license": "LGPL-3",
    "author": "Yerevan Digital Co",
    "maintainer": "Yerevan Digital Co",
    "website": "https://yerevandigital.com/",
    "support": "info@yerevandigital.com",
    "depends": [
        "base",
        "mail",
    ],
    "data": [
        "security/shift_checklist_security.xml",
        "security/ir.access.csv",
        "data/ir_sequence_data.xml",
        "report/shift_checklist_report.xml",
        "wizard/shift_checklist_force_close_wizard_views.xml",
        "views/shift_checklist_point_views.xml",
        "views/shift_checklist_shift_views.xml",
        "views/shift_checklist_line_views.xml",
        "views/shift_checklist_menus.xml",
    ],
    "demo": [
        "demo/shift_checklist_handover_demo.xml",
    ],
    "assets": {
        "web.assets_tests": [
            "shift_checklist_handover/static/tests/tours/**/*",
        ],
    },
    "images": [
        "static/description/banner.png",
    ],
    "uninstall_hook": "uninstall_hook",
    "installable": True,
    "application": True,
    "auto_install": False,
}
