# Shift Checklists & Handover

Free Odoo 20.0 app by Yerevan Digital Co, licensed LGPL-3.0 or later.
Opening and closing checklists with shift handover notes for any team: store, kitchen, front desk, warehouse. Point of Sale is not needed; an optional free POS add-on is available (see below).

## What it does

- **Shift points** (**Configuration > Shift Points**): a place where a team works shifts. Each point has a type (Store, Kitchen, Front Desk, Warehouse, Other), a responsible manager, a staff list (empty = everyone with Shift Checklists access) and its opening and closing tasks.
- **Tasks** have a name, instructions and three options: **Required**, **Needs Note**, **Needs Photo**. Tasks can be archived.
- **Shifts** are numbered per company (`SH/2026/00001`). A new shift copies the active tasks of its point, so later changes to the tasks do not change past shifts. A point has at most one running shift at a time.
- **Workflow**: *Opening* -> *In Progress* -> *Closed* (or *Cancelled*).
  - **Start Shift** needs every required opening item done or skipped with a reason and, when the point requires it and the previous shift left a note, the previous handover note acknowledged.
  - **Close Shift** needs every required opening and closing item done or skipped with a reason and, when the point requires it, a handover note. Items still to do (any phase) are marked **Missed**, and the final handover note is posted in the chatter.
- **Checklist items**: **Done** needs the note and/or photo when the task asks for them; **Skip** always needs a reason in the note; **Reset** puts an item back to To Do while the shift is running. The person and time are recorded; a handled item must be reset before its note or photo can change, so *Done By* stays true. Photos are resized to at most 1024 x 1024 px.
- **Handover**: the next shift sees the previous note at the top of its form and can click **I have read it**; reading is only required to start the shift when the point has **Require Handover Acknowledgement**. Each acknowledgement is listed on the reading shift and logged in the chatter of the previous shift.
- **Exceptions** (managers): required items that were skipped or missed, grouped by shift point, with filters, group by task, status or phase, and a graph view.
- **Force Close** (managers, with a reason; open items become missed) and **Cancel**.
- **My Shift** opens the user's running shift or starts one when the user has exactly one shift point; otherwise it shows the user's points with **Start Shift** / **Continue Shift**.
- **Shifts** menu: list, kanban (default on phones), calendar and form; filters *My Shifts*, *Running*, *Closed*, *With Exceptions*.
- **Phones**: on small screens, checklist items show as cards with large Done and Skip buttons.
- **PDF shift report** (**Print**): shift point, status, people and times, opening and closing tables (status, note, by, when, photo thumbnail), the handover note and who read the previous note.
- Chatter and activities on shifts and shift points.

## Requirements

- **Odoo 20.0** (minimum version; earlier versions are not supported). Uses Community modules only and has been tested on Odoo 20.0 Community.
- Depends on `base` and `mail` only.
- Python and PostgreSQL versions as required by Odoo 20.0. No external Python dependencies.
- Each person who works the checklist needs an Odoo user account: the Staff right implies *Internal User*.

## Installation

1. Put the `shift_checklist_handover` folder (and, for Point of Sale, `pos_shift_checklist_handover`) in a directory on your `addons_path` and restart Odoo.
2. Update the Apps list and install **Shift Checklists & Handover**.
3. If Point of Sale is installed (now or later), **Shift Checklists & Handover - POS** installs automatically.

## Configuration

1. **Settings > Users & Companies > Users**: in the **Shift Checklists** field, give each person **Staff** or **Manager**. The administrator is a Manager after installation.
2. **Shift Checklists > Configuration > Shift Points**: create a point, set its type, responsible manager and staff.
3. Tick or untick **Require Handover Note** and **Require Handover Acknowledgement** (both on by default).
4. Add the **Opening Tasks** and **Closing Tasks** with their Required / Needs Note / Needs Photo options. Drag to reorder.

## Access model

| Group | Shift points and tasks | Shifts and checklist items | Acknowledgements | Other |
|---|---|---|---|---|
| **Staff** (`group_shift_checklist_user`, implies Internal User) | Read | Create and run shifts of points where they are on the staff list or the list is empty. Change only the status, note and photo of items and the handover note. No delete. Closed and cancelled shifts are read-only for Staff (comments in the chatter stay possible). | Create their own; read those of their points | - |
| **Manager** (`group_shift_checklist_manager`, implies Staff) | Create, edit, delete | Full access | Full access | Exceptions, Configuration, Force Close, Cancel |

- Staff cannot set the state, people, dates or point fields of a shift directly, cannot mark items as missed, and cannot create checklist items (items are always copied from the point's tasks).
- **Multi-company**: shift points belong to one company; tasks, shifts, items and acknowledgements follow the company of their point. Users only see records of their allowed companies. Shift numbers use one sequence per company.

## Usage

1. Staff open **Shift Checklists > My Shift**.
2. If the previous shift left a note, read it and click **I have read it** (required when the point asks for it).
3. Work through the **Opening** tab: **Done**, or write the reason in the note and **Skip**. Click **Start Shift**.
4. Before leaving, work through the **Closing** tab, write the note for the next shift in **Handover**, and click **Close Shift**.
5. Managers check **Shift Checklists > Exceptions** and print shifts with **Print**.

## Known limits

- Translations (Armenian, Dutch, French, German, Italian, Russian and Spanish) are machine-made; corrections are welcome.
- **Armenian** needs one extra step, because Odoo 20.0 does not include it and languages cannot be created by hand:
  1. Activate the developer mode and open **Settings > Translations > Import / Export > Import Translation**.
  2. Enter a **Language Name** (for example *Armenian*) and the **Code** `hy_AM`, choose the file `shift_checklist_handover/i18n/hy.po`, and click **Import**. This creates and activates the language.
  3. Repeat for `pos_shift_checklist_handover/i18n/hy.po` when that module is installed, then select the language in the user preferences.
  4. Optional: Odoo stores the ISO code `hy_AM`; change it to `hy` in **Settings > Translations > Languages**.
- No scheduled shifts, reminders, weekday-specific tasks, copying of tasks between points, dashboard or portal access in this version.
- There is no shared-device or PIN login: each person uses their own Odoo user.

## Demo data

With demo data, the app creates the fictional "Harbor Street Bakery" with three shift points (Front Counter, Kitchen, Storage Room), their tasks, closed, running and cancelled shifts, and two users: Mila Hart (Staff) and Owen Clarke (Manager). The demo contains no photos.

## Testing

Run the tests on a throwaway database (the tour tests need Chrome or Chromium):

```
python odoo-bin -c <your odoo.conf> -d <test_db> \
  --addons-path=<odoo>/addons,<odoo>/odoo/addons,<path to this repo> \
  -i shift_checklist_handover \
  --test-tags /shift_checklist_handover \
  --stop-after-init
```

## Support

Yerevan Digital Co - https://yerevandigital.com/ - info@yerevandigital.com

## License

LGPL-3.0 or later. See the `LICENSE` file.
