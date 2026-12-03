# Shift Checklists & Handover for Odoo 20.0

Free Odoo 20.0 apps by [Yerevan Digital Co](https://yerevandigital.com/), licensed LGPL-3.0 or later.

Opening and closing checklists with shift handover notes for any team: store, kitchen, front desk, warehouse. Optional Point of Sale integration can block closing the register until required items are done or skipped with a reason; managers can override.

## Modules

| Module | Name | Depends on | Installs |
|---|---|---|---|
| [`shift_checklist_handover`](shift_checklist_handover/README.md) | Shift Checklists & Handover | `base`, `mail` | manually (the app) |
| [`pos_shift_checklist_handover`](pos_shift_checklist_handover/README.md) | Shift Checklists & Handover - POS | `shift_checklist_handover`, `point_of_sale` | automatically with Point of Sale |

- **shift_checklist_handover**: shift points with opening and closing tasks (required, needs note, needs photo), shifts with done / skip-with-reason, handover notes the next shift acknowledges, Exceptions for managers, force close and cancel, PDF shift report, phone-friendly card view, Staff and Manager rights, multi-company.
- **pos_shift_checklist_handover**: links a register to a shift point, shows the checklist status in the Closing Register screen, can block closing for ordinary POS users until required items are done or skipped with a reason and the handover note is written, closes the shift with the session and stores expected cash, counted cash and the difference on the shift.

## Requirements

- Odoo 20.0 (minimum version; earlier versions are not supported). Uses Community modules only and has been tested on Odoo 20.0 Community.
- No external Python dependencies.
- Translations: Armenian, Dutch, French, German, Italian, Russian and Spanish (machine-made). Armenian has to be imported once, see the module READMEs.

## Installation

Add this repository to your `addons_path`, update the Apps list and install **Shift Checklists & Handover**. See each module's README for configuration, access rights, usage and tests.

## Support

info@yerevandigital.com - https://yerevandigital.com/

## License

LGPL-3.0 or later. Each module contains its `LICENSE` file.
