# TimberTrack: design notes (version 3.16.1)

## People and permissions

There are three kinds of login: owner, accountant and staff. Aditya and Bharat share one owner login. Permissions are flags on each person; the owner has all of them.

| Permission | Allows | Owner | Accountant | Staff |
|---|---|:---:|:---:|:---:|
| `plan` | Planning, Truck fixed, Cancel; add wood types | ✓ | | |
| `finance` | Bills, payments, balances; **view** rates and expenses | ✓ | ✓ | |
| `rates` | **Enter** sawmill rate cards and item rates | ✓ | | |
| `expenses` | **Enter** freight and other charges | ✓ | | |
| `people` | Logins, permissions, settings | ✓ | | |

- **Changing a flag:** any flag can be given to another person from More → Team without a database change.
- **Owner-only actions:** only the owner can create another owner, grant `people`, or reset an owner's password. The `team-admin` function checks this.

## Staff: from truck to Delivered

On every truck, staff see **one big next-step button** that says what to do next (owner, 30 Nov 2026). A small "Change stage" link is under it for corrections.

1. **Add Truck** (the first quick action on the home screen; nothing else sits at the top right).
   - Enter the date, truck number, capacity (30 or 35 ton, or another figure), driver name and phone. The transporter is on the owner login only.
   - The **photo of the driver beside the truck is compulsory**: **Take photo** opens the camera, **Upload** picks a photo already on the phone (3.11; also on the truck's page as Retake photo / Upload). Without it, a red box reads "Driver photo with truck is mandatory.", the photo tile is outlined in red, and nothing is saved.
   - The driving licence and C-Book are optional. When missing they show "Not Provided" in grey.
   - The truck is saved straight at **Under loading**. There is no "Going to load" stage any more.
2. **Add sawmill** when the truck is at it, with one field only (3.14): the **party name** (the name the business, staff and transporters use for that sawmill). Pick a saved name or type a new one; a new name is saved for everyone. There is no owner name box: the office keeps a mill's owner name and phone on the Mills page, and the owner and accountant see that saved owner name on each sawmill of the truck. Staff never see it.
3. **Add wood item** (3.13, owner's design): wood type (from the saved list), then **Item description**, then **Load for: Rajasthan or Others** (two big buttons).
   - **Rajasthan:** Small, Medium and Large quantity boxes appear together (the mill works out the three quantities in its own Excel). One Add item saves one wood item for each size filled in, so rates and the PDF stay per size. A description is optional and is one note for all sizes, without piece counts.
   - **Others:** no sizes. The description is required (for example "Firewood – round cutting"), with any number of lines, each with its own number of pieces (+ Add description, × removes a line), then the quantity.
   - Unit for both: CFT, CBM, RFT, SFT, Tons or Pieces. In the database an Others item is a wood item with no size; displays, the PDF and Excel show it as "Others".
   - Editing a Rajasthan item opens with Rajasthan pressed and its own size filled in; filling another size there adds a new item for it.
4. **Loading done at the sawmill + weigh slip.** Take that sawmill's slip photo. There is no net weight box (3.12): the slip photo is the record. A truck may take its full load at one sawmill, or go on to the next one (Add sawmill again).
5. **Loading document:** a preview on the load page, and **Export Staff PDF** (below).
6. **Truck Loaded.** This is refused while any sawmill has no weigh slip; any item not yet marked done is finished automatically. **Staff stop here** (3.12): the page says "Loading completed", and the database refuses a staff login that tries to move the truck to In transit, Delivered or Completed, or to change a truck that has left.
7. **After Loaded** (owner or accountant): In transit, then Delivered. Staff still see the truck as Loaded (purple) on their list for 30 days from its date, then it drops off; they can send a **short update** ("crossed Nagpur") to the office but do not see updates or history.

**Staff home (3.12):** a big + Add Truck button, the trucks Under loading, and the trucks Loaded in the last 30 days. No stage tiles, no pending-documents bar. **Staff Mills page:** mill name and village/area, with a search box; no phone numbers, owner names or buttons.

**Save load** sits left of Share on WhatsApp at the bottom of every load. Entries are saved the moment they are added; Save load checks that the office has them (it needs signal), warns if an update was typed but not sent, and goes back to the loads list.

There are **no "reason" boxes** anywhere (owner, 30 Nov 2026). The history still records who changed what, before and after, and when.

The **piece tally** is for the office (owner or accountant), from the paper sheet; staff do not see it. It is optional: most counts are done on paper and worked out in the Excel template.

## Owner

- **New load** (Planning, from the home screen's quick actions): buyer, destination and truck size. Then **Truck fixed**: truck, driver and transporter. Then **Under loading**, when the truck is at the first sawmill.
- **Completed (owner only):** the last step after Delivered, "Complete (approve)", with one optional note. The load then shows "Completed by …" with the exact time and the note. Completed loads bill like Delivered ones.
- **Owner copy of the loading document:** the same PDF with a Rate and Amount column and the purchase amount.
- **5 · Final weigh slip and export (from In transit on):** the owner uploads the final weighbridge slip (photos or PDFs, more than one allowed; kept in the storage folder `final/`). **Export PDF** gives the owner copy with the final slip on its last page; **Export Excel** gives this one load's workbook (no business-wide balances). The accountant sees the slip and both exports but does not upload. The database allows only the owner to add it, only from In transit on, and lets only finance logins read the row or the file.
- **Delete load** also removes the load's photos, slips and receipts from the file storage.
- **Freight and charges:** + Add expense on a load, with the category, amount, who was paid, an optional sawmill and an optional receipt photo. The Expenses screen shows the month by category and trip by trip.
- **Sawmill rates:** choose a sawmill, then + New rate (wood, size or any, unit, rate, start date). On a load, Set rate on each item suggests the rate in force on the load date. A new rate never changes rates already saved.
- **Home screen:**
  - loads with a major change since you last checked (red);
  - missing documents (amber);
  - loads by stage;
  - freight and expenses this month;
  - money to collect and to pay.

## Accountant

- **Can view:** rates and expenses, without changing them.
- **Bills:** once a load is Delivered (or Completed), + Create bill (invoice number and date, sale quantity and rate, GST amount, credit days).
- **Bill status moves by itself:** Ready to bill → Billed → Payment pending (part paid or overdue) → Paid.
- **Payments:** from buyers, to sawmills and to transporters, with balances per party.

## Updates and history

- **Who:** the owner and the money logins (finance or expenses). Staff read none of it; the database does not return it to them. Staff can still post a short update, which the owner and accountant see.
- **Major only:** each history row is marked `major` by the database (`v2_is_major`). Major (owner, 30 Nov 2026): rates (sawmill rate cards by size, the rate on each wood item), freight and charges, bills, payments, short updates (notes) and the owner's Completed step with its note. Trucks, sawmills, wood items, tallies, weigh slips and stage moves are recorded but not shown, and come out in the Excel export.
- **Red flags** count major changes only.
- **Labels (3.10):** every update starts with the truck number and the sawmill (party) it is about. An update about one sawmill (its wood-item rate, a charge linked to it, a payment to it, its rate card) names that sawmill; an update about the whole truck (freight, bill, a note, Completed) names every sawmill on the truck. Bills and buyer payments also name the buyer.
- **Search (3.7):** the Updates screen searches by truck number (spaces and dashes ignored) or mill name. A truck number finds every major update on that truck's loads. A mill name finds the mill's rate cards and payments, its own wood-item rates and sawmill-linked charges, and the truck-level updates (freight, bills, notes, Completed) of the loads that went to that mill. Rate cards, which belong to no load, are headed with the sawmill's name and open the rates page at that sawmill.

## Attendance and daily updates (3.15)

The owner's answers (3 Dec) and decisions (4 Dec): same app, own screens; staff attendance first, the mill section next.

- **My day** (menu bar, staff and accountant): Present, Half day or Absent; **Where I went today** (+ Add place: pick a saved mill or type any place, and what was done there); **Day-end note**; this week's target from the owner; **My week** (Sunday to Saturday). Home shows a grey reminder until today is marked; it never blocks work.
- **Editing:** today only, until midnight (India time). An earlier day is corrected by the owner. Overtime is marked by the owner only.
- **Owner** (Attendance in the menu bar since 3.15.1, or the Attendance today card on Home): one week per screen, one row per person (everyone except the owner login), totals for today, days worked under each name (a half day counts ½), absences and overtime days. Tap a day: places, notes, then Edit this day (mark, overtime, note). Tap a name: that person's week, target (Edit) and **Changes this week** (who, when, what). **+ Add holiday**: not counted as absences. **Download week (Excel)**: Attendance, Places and Notes sheets.
- **Colours:** present green P, half day yellow ½, absent red A, holiday blue H, not marked grey –, overtime OT. No fixed weekly off: an unmarked day stays grey.
- **Weekly summary:** the week grid is the summary; the owner checks it on Saturday evening.

## Mill side (3.16)

Krishna and the owner, 3–4 Dec: one app, two sides. Loads stays as it was; the Mill side is for the business's own saw mills and local transport.

- **Switch:** people with both get a **Loads | Mill** switch on Home and in More, and the menu bar changes with the side. Mill side: Home, Attendance, Vehicles, Expenses, More. A **Mill staff** login (role `mill`) opens on the Mill side only and is not on the Loads staff attendance (the supervisor's sheet covers the mill).
- **Permissions** (More → Team): *Mill entries* (`perm_mill`: today's mill expenses, own entries only) and *Mill attendance sheet* (`perm_mill_att`: the supervisor). Each vehicle names one person who updates it (`vehicles.keeper_id`).
- **Our mills** (owner, More): mill name and place. Workers, vehicles and expenses belong to a mill; with one mill the app never asks which.
- **Attendance sheet:** Home shows today's list: P, ½, A in one tap; a name opens Overtime (OT) and a note. The week grid (Sunday to Saturday) has days worked, half days, absences and OT under each name, a Download (Excel), and for the owner "Changes this week". The supervisor marks today only; the owner corrects any day. The register's Sunday column is empty, so nothing is assumed about a weekly off: an unmarked day stays grey.
- **Vehicles:** a card per vehicle with + Trip and + Money to driver (the owner also has + Fuel). The vehicle page shows the week day by day: trips (from → to, what for, km from the readings) and money. Status: Running, Under repair, Not running.
- **Expenses:** item, optional quantity and unit, amount, note. Kinds: Mill expense, Monthly expense, Money to driver, Vehicle fuel, Vehicle repair, Other vehicle expense. Week or month view with a total; the office filters by kind and downloads Excel.
- **Mill summary** (owner and accountant): week or month, money by kind, by vehicle (trips, km, driver, fuel, repair) and by mill, plus the workers' days and the list of leaves, half days and OT (owner). Excel: Summary, Expenses, Trips, Mill attendance.
- **Owner's Updates:** the first card is the week's attendance with only leaves (A), half days (½) and overtime (OT), for staff and for mill workers.
- **Not yet:** incoming loads, outgoing loads and production from the mill register (needs the owner's 9×8 answer and the accountant's rates).
- **Updates by itself:** when the app starts or comes back to the screen it checks the published version and reloads if a newer one is out (not while a form is open).

## Sign out (3.16.1)

Sign out signs out **this phone only** (the owner login is shared by two phones), and it always works: if the server cannot be reached or an old session can no longer be refreshed, the saved session is removed on the phone and the app starts again at the login.

## Loading PDF (staff)

- **Title:** **TRUCK LOADING / DISPATCH DETAILS**, marked as an operational document, not a tax invoice.
- **Header:** load reference, document and loading dates, truck number, capacity and driver. No destination, no kata net weight and no consignor/consignee blocks (owner, 3 Dec 2026).
- **Table:** **Sl. No. · Saw Mill Name · Name of Product · Size · Quantity · Unit**.
  - The whole load, sawmill by sawmill: each sawmill's name appears once, beside all its rows, and its wood is listed Small → Medium → Large.
  - The heading repeats on every page.
  - Columns are fixed, so nothing is cut off on A4.
- **Below the table:**
  - quantity by unit;
  - weigh slips per sawmill;
  - remarks.
- **Footer:** Prepared by (name and time) only.
- **Photos at the end:** the driver beside the truck, then every weigh slip photo, sawmill by sawmill, two to a row (a weigh slip kept as a PDF is named, to open in the app).
- **No money:** the staff PDF is built only from a list of permitted fields. It never contains a rate, amount, GST, freight, bank or payment detail, even when the owner makes it. The only piece counts are the ones staff write in the item descriptions (listed under the wood); tally counts are not printed.
- **Preview:** the same layout is shown on the load page, above the Export button.
- **Owner copy:** a separate button for logins that may see rates. Same layout plus Rate and Amount columns and the purchase amount; titled OWNER COPY.

## Weigh slips

- **One box per sawmill,** numbered and named, showing "Not Uploaded" or how many slips are in. A sawmill can have several slips.
- **Always tied to its sawmill:** the database refuses a slip with no sawmill, or with a sawmill from another truck.
- **Setting:** "Every sawmill needs a weigh slip before Loaded" is on by default.

## Piece tally

Entered by the owner or accountant (staff do not see it). Size buttons above the grid (Small, Medium, Large, All sizes, each with its piece count) show only that size's lengths. See [CFT_TALLY.md](CFT_TALLY.md).

## Database

| Table | Holds |
|---|---|
| `profiles` | Person, role, permission flags |
| `loads` | The truck trip: date, stage, truck, capacity, driver, transporter, party, destination, e-way bill (`net_weight_t`, the kata net weight, is kept for old loads; the app no longer asks for it) |
| `load_allocations` | One sawmill on one trip: owner name, reached time, loading-done time (the older `party_name`, `notes` and `slip_net_weight_t` columns are kept for past loads) |
| `sawmills` | Mill name, village/place and area: what every login sees |
| `sawmill_contacts` | A mill's owner/contact name, phone and notes. Read and written only by the office (`v2_office()`: Planning, Finance or Expenses permission), so staff phones never receive them (3.12) |
| `load_lines` | Wood items: wood type, size, quantity, unit, status; `details` (the item descriptions, each `{d, pcs}`, 1 to 50, checked by the database) with `dimensions` as the same text for older screens; `tally_id` when made by a tally |
| `load_tallies` | Piece counts by thickness × length × width for one wood at one sawmill |
| `line_prices` | Purchase rate and adjustment on an item (money) |
| `sawmill_rates` | Rate cards; insert-only, so history is kept |
| `load_costs` | Freight and charges: category, amount, paid to, receipt, optional sawmill |
| `load_billing`, `payments` | Bill per load; payments from buyers, to sawmills and transporters |
| `load_files` | Driver photo, licence, C-Book, weigh slips (with sawmill), the final weigh slip (owner adds, owner and accountant read), other photos |
| `parties` | Buyers and transporters (office only since 3.12; staff loads show no buyer) |
| `wood_types`, `expense_categories`, `app_settings` | Saved lists and rules |
| `activity` | Every change: before → after, person, exact time, note (the completion note, or an automatic description), stage, who may see it, and `major` (computed) |
| `load_reviews` | Each person's "checked" time per load (the red flags) |
| `attendance` | One mark per person per day (present, half, absent), overtime (owner only), note, day-end note, time marked (3.15) |
| `day_visits` | Places a person went on a day (a saved mill or any place) and what they did there |
| `holidays` | The owner's holidays (date and name) |
| `weekly_targets` | The owner's target for one person for one week (week starts Sunday) |
| `attendance_history` | Every change or removal of attendance and places: old and new values, who, when (owner reads; written only by the database) |
| `mill_units` | Our own mills (owner) |
| `mill_workers` | Mill workers (no login), their work, still working or not |
| `mill_attendance` | The supervisor's sheet: one mark per worker per day, overtime, note |
| `vehicles` | Vans and lorries: number (stored in capitals without spaces), type, mill, the one person who updates it, status |
| `vehicle_runs` | Trips: day, from, to, what for, km readings |
| `mill_expenses` | Mill expenses, monthly expenses and vehicle money (driver, fuel, repair, other) |
| `mill_history` | Every change or removal of mill attendance, trips and expenses (owner reads; written only by the database) |

- **Views:** `v_loads`, `v_allocations`, `v_lines` and `v_balances` run with the caller's rights, so staff get blank money columns.
- **Trucks and drivers** are kept on the trip, so there are no extra screens to manage.

## Rules enforced in the database

- **Owner-only stages:** Planning, Truck fixed and Cancel. Loads in those stages are never returned to staff. **Completed** is set (or undone) by the owner only, and only after Delivered.
- **Stage order:**
  - no load leaves Planning without a truck number;
  - "Going to load" no longer exists: an older phone that sends it is stored as Under loading;
  - a sawmill added while the truck is loading gets its arrival time;
  - the driver photo is required before sawmills are added and from Loaded on.
- **Loaded:** needs at least one item, all items done, and a weigh slip for every sawmill. After Loaded, sawmills, items and tallies are locked: move back to Under loading first.
- **Same truck only:** a weigh slip or an expense can only point to a sawmill on the same truck.
- **Money:** the money tables are not readable by staff, and expense receipts can't be opened by staff in storage. The anonymous key reaches no table at all.
- **Attendance (3.15):** a person reads and writes only their own days; inserts only for today (`v2_today()`, India time), changes and removals only on today's rows; overtime only by the owner; holidays and weekly targets written by the owner; the change history read by the owner only and written by a trigger.
- **Truck that has left / cancelled load (3.16.1, 020):** staff cannot add, change or remove the sawmills or wood items of a truck that is In transit, Delivered or Completed (the owner and accountant can), and only the owner (Planning permission) can change a cancelled load or anything on it. Staff can still add photos.
- **Mill side (3.16):** the supervisor, the vehicle's person and mill staff add and change only today's entries (`v2_mill_rules`); the owner changes any day; the office enters expenses for any date; vehicle fuel only by the owner; monthly expenses only by the owner or the office; mill staff read only their own expenses; only the supervisor and the owner read the workers and the sheet; vehicles and trips only for the office and that vehicle's person; who made an entry is set by the database.
- **History:** read only by the owner and the money logins; staff get none. Rate cards can't be edited or deleted, and nobody can edit or delete the history.

## Decisions

| Choice | Why |
|---|---|
| Rules in the database, not only on screen | Hiding a button is not security. A staff phone never receives money, even through the API. |
| One trip, many sawmills, many items | That is how trucks are loaded. Each sawmill keeps its own items, weigh slips and charges. |
| Under loading starts at the sawmill | The owner asked that the stage shows where the truck really is. |
| Piece tally computed in the database | The CFT can't drift between phones, and it matches the owner's Excel workbook exactly. |
| One HTML file, no build step | Easy to host anywhere, quick on cheap phones, easy to hand over. |
| Shared sizes for every wood | The owner confirmed that Small / Medium / Large mean the same lengths for all woods. |
