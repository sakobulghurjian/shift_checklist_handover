# Shift Checklists & Handover - POS

Free Point of Sale add-on of **Shift Checklists & Handover** for Odoo 20.0, by Yerevan Digital Co, licensed LGPL-3.0 or later.
It installs automatically when both `shift_checklist_handover` and `point_of_sale` are installed.

## What it does

- **Register setting**: in the Point of Sale settings, the **Shift Checklist** setting links a register to a **Shift Point** and offers **Block closing** (off by default).
- **Opening the register** links the running shift of that point to the new POS session, or starts a new shift. If the running shift is already linked to another open session, the new session is not linked.
- **Closing Register screen**: shows "Shift checklist: x/y done" (opening and closing items done or skipped), the number of required items still open, warns when the handover note is missing, and has an **Open checklist** button that opens the shift in a new browser tab.
- **Block closing**: while any required checklist item (opening or closing) is neither done nor skipped with a reason, or the handover note required by the point is missing, **Close Register** shows a "Shift checklist not finished" dialog listing what is missing and the register stays open. The server runs the same check when the register closes and refuses to move a session with a shift checklist to another register or to reopen it. POS users who are not allowed on the shift see only the number of open items, not the checklist.
- **Managers can override**: a shift Manager can force close (with a reason, logged) or cancel the linked shift; the register can then close. If the block is on but no valid shift is linked to the session (block enabled or point changed while the register was open, archived point), ordinary users cannot close; a Point of Sale administrator or shift Manager can, and it is logged on the session. Changing the Shift Point or Block closing while the register is open is logged on the session too.
- **One register per blocking point**: a shift point used by a register with **Block closing** cannot be used by another register.
- **Closing the register closes the shift**: items still to do are marked **Missed** (optional items too, also with the block on); only required items appear in Exceptions. Links are posted in the chatter of the session and of the shift. A shift that no longer matches the register's shift point (changed while the register was open) is not closed.
- **Cash on the shift**: opening cash (counted when the register was opened), expected cash (the cash statement balance at closing), the cash counted in the Closing Register screen and the difference (counted minus expected). This reuses the cash count Odoo already asks for. Shown on the shift form, as an optional column in the shift list, and in the PDF shift report. If storing it fails, the register still closes and a warning is logged.
- **Buttons**: the POS session form has a **Shift Checklist** button, the shift form a **POS Session** button.
- Registers without a shift point close exactly as before.

## Requirements

- **Odoo 20.0** (minimum version; earlier versions are not supported). Uses Community modules only and has been tested on Odoo 20.0 Community.
- `shift_checklist_handover` (free) and `point_of_sale`.
- No external Python dependencies.

## Installation

1. Put `shift_checklist_handover` and `pos_shift_checklist_handover` in a directory on your `addons_path` and restart Odoo.
2. Update the Apps list and install **Shift Checklists & Handover**. With Point of Sale installed, this add-on installs automatically; otherwise it installs as soon as Point of Sale is installed.

## Configuration

1. Create the shift point and its tasks in **Shift Checklists > Configuration > Shift Points**.
2. Go to **Point of Sale > Configuration > Settings** and select the register at the top.
3. In **Shift Checklist**, choose the **Shift Point**. Tick **Block closing** if ordinary users may only close the register once required items are done or skipped with a reason and the required handover note is written. Save.
4. Open the register. The shift starts with it.

## Access model

- Every Point of Sale user (`point_of_sale.group_pos_user`) also gets **Shift Checklists Staff** and sees the Shift Checklists menu.
- The cashier who opened the register may read and work on its linked shift while the shift is running and the session is open, even when not on the shift point's staff list. This right ends when the session closes.
- Only Point of Sale administrators and shift Managers can change **Shift Point** and **Block closing** on a register.
- POS users and managers cannot change by hand which shift a session is linked to; the link is set only when the register opens.
- While the register is open, its linked shift cannot be closed from the backend; a shift Manager can force close or cancel it.

## Usage

1. Open the register: the cashier works through the opening and closing items in **Shift Checklists > My Shift** or via **Open checklist** from the closing screen.
2. Click **Close Register**. With the block on and items open, the dialog lists them; finish them, write the handover note, and close again.
3. Review the cash difference on the shift or in its PDF report.

## Known limits

- Translations (Armenian, Dutch, French, German, Italian, Russian and Spanish) are machine-made; corrections are welcome.
- **Armenian** needs one extra step, because Odoo 20.0 does not include it and languages cannot be created by hand:
  1. Activate the developer mode and open **Settings > Translations > Import / Export > Import Translation**.
  2. Enter a **Language Name** (for example *Armenian*) and the **Code** `hy_AM`, choose the file `pos_shift_checklist_handover/i18n/hy.po`, and click **Import**. This creates and activates the language.
  3. Repeat for `shift_checklist_handover/i18n/hy.po` when that module is installed, then select the language in the user preferences.
  4. Optional: Odoo stores the ISO code `hy_AM`; change it to `hy` in **Settings > Translations > Languages**.
- The handover note is not shown in the POS opening screen, and opening the register is never blocked.
- One register per running shift: a second register linked to the same point while the first session is open does not get the shift.

## Demo data

With demo data, the demo register *Bakery Shop* (from Point of Sale demo data) is linked to the "Front Counter" shift point of Harbor Street Bakery with **Block closing** on.

## Testing

Run the tests on a throwaway database (the tour test needs Chrome or Chromium):

```
python odoo-bin -c <your odoo.conf> -d <test_db> \
  --addons-path=<odoo>/addons,<odoo>/odoo/addons,<path to this repo> \
  -i shift_checklist_handover,pos_shift_checklist_handover \
  --test-tags /shift_checklist_handover,/pos_shift_checklist_handover \
  --stop-after-init
```

## Support

Yerevan Digital Co - https://yerevandigital.com/ - info@yerevandigital.com

## License

LGPL-3.0 or later. See the `LICENSE` file.
