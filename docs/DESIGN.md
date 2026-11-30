# TimberTrack: design notes (version 3.11)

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
2. **Add sawmill** when the truck is at it, with two fields only: the **party name** (the name the business, staff and transporters use for that sawmill) and the **owner name** (optional). Pick a saved name or type a new one; a new name is saved as a sawmill for everyone, and a saved name typed in any capitals or spacing is matched to it. The saved owner name fills in by itself. The time is recorded as the truck's arrival at that sawmill.
3. **Add wood item:** wood type (from the saved list), size Small / Medium / Large or **Other**, **Item descriptions**: any number of lines, each a description with its own number of pieces (for example "6 ft × 5 in" 60 pcs and "4 ft round" 40 pcs inside one Small item; + Add description, × removes a line; optional, but needed when the size is Other). The load shows each line and the pieces total; the item keeps one total quantity and unit (CFT, CBM, RFT, SFT, Tons, Pieces). Pieces are a unit, not a separate field. Units are never added together: a load shows, for example, "900 CFT + 100 Pieces". Items have no status on screen.
4. **Loading done at the sawmill + weigh slip.** Take that sawmill's slip photo; the net weight is optional. A truck may take its full load at one sawmill, or go on to the next one (Add sawmill again).
5. **Loading document:** a preview on the load page, and **Export Staff PDF** (below).
6. **Truck Loaded,** entering the kata net weight of the whole truck. This is refused while any sawmill has no weigh slip; any item not yet marked done is finished automatically.
7. **In transit:** send the driver an "Ask location" WhatsApp message. Staff can **send a short update** ("crossed Nagpur") to the office; they do not see updates or history.
8. **Delivered.**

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

## Loading PDF (staff)

- **Title:** **TRUCK LOADING / DISPATCH DETAILS**, marked as an operational document, not a tax invoice.
- **Photo first:** the photo of the driver beside the truck, top left (made small enough for the PDF), with the header beside it.
- **Header:** load reference, dates, destination, truck number, capacity, driver and kata net weight.
- **Parties:** dispatch-from (the business and the sawmills) and the consignee.
- **Table:** **Sl. No. · Saw Mill Name · Name of Product · Size · Quantity · Unit**.
  - The whole load, sawmill by sawmill: each sawmill's name appears once, beside all its rows, and its wood is listed Small → Medium → Large.
  - The heading repeats on every page.
  - Columns are fixed, so nothing is cut off on A4.
- **Below the table:**
  - quantity by unit;
  - weigh slips per sawmill;
  - remarks.
- **Footer:** prepared by, driver acknowledgement, loading confirmation.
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
| `loads` | The truck trip: date, stage, truck, capacity, driver, transporter, party, destination, e-way bill, kata net weight |
| `load_allocations` | One sawmill on one trip: owner name, reached time, loading-done time, slip net weight (the older `party_name` and `notes` columns are kept for past loads) |
| `load_lines` | Wood items: wood type, size, quantity, unit, status; `details` (the item descriptions, each `{d, pcs}`, 1 to 50, checked by the database) with `dimensions` as the same text for older screens; `tally_id` when made by a tally |
| `load_tallies` | Piece counts by thickness × length × width for one wood at one sawmill |
| `line_prices` | Purchase rate and adjustment on an item (money) |
| `sawmill_rates` | Rate cards; insert-only, so history is kept |
| `load_costs` | Freight and charges: category, amount, paid to, receipt, optional sawmill |
| `load_billing`, `payments` | Bill per load; payments from buyers, to sawmills and transporters |
| `load_files` | Driver photo, licence, C-Book, weigh slips (with sawmill), the final weigh slip (owner adds, owner and accountant read), other photos |
| `sawmills`, `parties` | Sawmills; buyers and transporters |
| `wood_types`, `expense_categories`, `app_settings` | Saved lists and rules |
| `activity` | Every change: before → after, person, exact time, note (the completion note, or an automatic description), stage, who may see it, and `major` (computed) |
| `load_reviews` | Each person's "checked" time per load (the red flags) |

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
