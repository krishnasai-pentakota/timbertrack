# TimberTrack

**A phone-first operations app for a timber trading business:** trucks that load at one or more sawmills, piece-by-piece CFT tallies, a weigh slip for every sawmill, money that only the owner enters, and a history of every change.

Personal project, designed and built end to end by Krishna Sai Pentakota for **Aditya Traders**, a timber trader that trucks wood from sawmills in Andhra Pradesh to buyers in Rajasthan. Live since 27 Nov 2026.

![Four phone screens: the owner's home screen, Add Truck with the red "driver photo is mandatory" warning, the piece-tally grid, and the weigh-slip section with one slip per sawmill](docs/screenshots/hero.png)

## Links

| | |
|---|---|
| **Live app**: owner, accountant and staff sign in here (Vercel, from 4 Dec 2026) | https://aditya-timbertrack.vercel.app/ |
| **Demo**: the same app with sample data, no sign-in; switch between owner, accountant and staff at the top | https://aditya-timbertrack.vercel.app/demo/ |
| **Walkthrough**: every stage, screen by screen | https://aditya-timbertrack.vercel.app/demo/guide.html |
| Same app on GitHub Pages (both are published together from `apps/aditya` of the site repo) | https://krishnasai-pentakota.github.io/aditya/ |

## The problem

- **One truck, several sawmills.** A 30 or 35-ton truck often takes its load from two or three sawmills. Each sawmill has its own wood, sizes, quantities and weigh slip, but it is still one trip.
- **Counting on paper.** At the sawmill, staff count sawn pieces on a paper grid (length × width), and someone later types the counts into an Excel workbook that works out the CFT.
- **Money is private.** Freight, sawmill rates, bills and payments must stay with the owner and the accountant, and never reach the staff's phones.
- **Changes go unnoticed.** A truck's details change many times a day. The accountant checks every day and must see what changed without being told.

## What it does

- **Loads and stages:** Planning → Truck fixed → Under loading → Loaded → In transit → Delivered → Completed (the owner's approval, with an optional note), then the bill moves through Ready to bill → Billed → Payment pending → Paid.
- **Add a truck:** truck number, capacity (30 or 35 ton) and driver; the truck starts at Under loading. A **photo of the driver beside the truck is compulsory**: without it a red warning shows and nothing is saved. The driving licence and C-Book are optional and show "Not Provided" when missing.
- **One big next-step button for staff:** it always says what to do next on that truck: Add sawmill, Add wood item, Loading done at the sawmill (with its weigh slip), Truck Loaded. **Staff stop at Loaded** (3.12): they see only Under loading and Loaded, a truck that has left stays on their list as Loaded for 30 days, and the database does not let a staff login move a truck further or change one that has left. The owner or accountant moves it to In transit and Delivered.
- **Sawmills and wood items:** add any number of sawmills to one truck, each by the name everyone calls it (pick a saved one or type a new one), and any number of wood items to each sawmill: wood type, size Small / Medium / Large or Other, any number of item descriptions, each with its number of pieces (for example "6 ft × 5 in" 60 pieces and "4 ft round" 40 pieces in one Small item; needed when the size is Other), quantity and unit. **Save load** (left of Share on WhatsApp) confirms that the office has everything and goes back to the list. Units are never mixed (CFT, CBM, RFT, SFT, Tons, Pieces).
- **Arrival and loading:** adding a sawmill to a truck records the time the truck is there. "Loading done" takes that sawmill's weigh slip, and the truck can't be marked Loaded until every sawmill has one.
- **Piece tally (office only):** a phone version of the paper grid, entered by the owner or accountant from the paper sheet. Pick Small, Medium or Large to see only that size's lengths. The database works out CFT exactly as the owner's Excel workbook does, and splits it into Small, Medium and Large (details below).
- **Loading PDF for staff:** *TRUCK LOADING / DISPATCH DETAILS*, previewed on the load page. The truck details, then the whole load sawmill by sawmill, each sawmill's wood in Small → Medium → Large order, with the columns Sl. No. · Saw Mill Name · Name of Product · Size · Quantity · Unit; then "Prepared by", and at the end the photo of the driver beside the truck and every weigh slip photo, sawmill by sawmill (3.12). It contains no rates, amounts, GST, freight, bank details or consignor/consignee blocks, and no kata net weight (only the slip photos).
- **Mills (3.12):** staff see each mill's name and village/area only; mill phone numbers and owner names are kept in a separate table the database sends only to the owner and accountant. The owner and accountant search a mill and open its loads by date (truck, wood, size, quantity, weigh slip).
- **Owner's money:**
  - Sawmill rate cards (Small / Medium / Large per unit, from a date) keep their full history. A new rate never changes past loads.
  - Purchase rate on each wood item.
  - Freight and charges by category (Truck Freight, Fuel, Toll, Hamali / Loading, Unloading, Weighbridge Charges, Other), with receipt photos.
- **Accountant:** creates bills (invoice, credit days and GST: without GST, or CGST + SGST / IGST at the rate chosen, the database works out the tax), records payments from buyers and to sawmills and transporters, and sees balances.
- **GST and freight (3.18):** a sawmill that gives GST bills has its GST setting (owner only); its item rates start with it and the amount owed to the sawmill includes the GST. On each load the bill comes first, then freight: every payment to the transporter says whether Aditya Traders or the party paid it, with the balance still to pay (the party's payment does not change the buyer's bill; the accountant decides that).
- **Who changed what (owner and accountant only):**
  - Every change keeps the person, the exact time, what changed and the stage at that moment. There are no "reason" boxes: the only note is the owner's, when he completes a load.
  - Only **major** changes are shown and raise red flags: rates (the sawmill's rate for each size and the rate on each wood item), freight and charges, bills and payments, staff's short updates, and the owner's Completed note. Trucks, sawmills, wood items, weigh slips and stage moves are still recorded and come out in the Excel export.
  - Each person has their own "checked" mark, so a major change since they last looked shows in red.
  - Staff see no updates or history at all, but can send a short update ("crossed Nagpur") to the office.
  - Nobody can edit or delete the history.
- **Attendance and daily updates (3.15):** staff and the accountant open **My day** once a day: Present, Half day or Absent, the places they went (a saved mill or any place) with what they did there, and a day-end note. Today's entry can be changed until midnight; an earlier day only by the owner. The owner sees everyone's week (Sunday to Saturday) on one screen: green P, yellow ½, red A, blue H for the owner's holidays, grey for not marked, OT for overtime (owner only). Tap a day for its places and notes, tap a name for that person's week, weekly target and every change. The week downloads as Excel (Attendance, Places, Notes).
- **Opening page and sign-in (3.18):** the logo, then two choices, **Loads App** and **Mills App**, each with its own sign-in. A Mills App login is refused on the Loads App and the other way round; the owners and the office use both. Logins are made only by an owner. **Forgot password:** the person asks from the sign-in page, an owner approves it in the app and reads out a 6-digit code (once, 30 minutes, 5 tries), and the person sets a new password with it.
- **Mills App day book (3.18):** each of our mills (Sabbavaram Mill, Ramachandrapuram Mill, + Add New Mill) keeps a book, and each mill login sees only its own mill. The mill's page is the month: saved days in green, holidays, days started but not saved, days not filled in red. Each day has five parts in order: **1 Attendance** (workers P / ½ / A, OT, outside labourers) → **2 Production** → **3 Incoming loads** (supplier, wood, quantity, rate → amount) → **4 Outgoing loads** (money received) → **5 Cash book** (cash in and out, cash in hand at the start and end of the day). A part with nothing that day is ticked "No data"; a closed mill is saved as a Holiday; **Save the day** works only when all five are done (checked by the database too), with the supervisor's note. **Weekly pay** (Sunday to Saturday): daily wage × days (a half day is half) + a fixed OT amount per OT day, plus outside labour; PDF to share, WhatsApp text and Excel; shown on the owner's Mills home. **Wood suppliers:** what we gave (advances, including ones the owner paid directly) against the wood received.
- **The book like the paper register (3.19):** made from a photo of the Sabbavaram register (week 29 Nov – 5 Dec). The supervisor writes on paper and types it in later, so mill staff can fill or correct any day that is **not saved yet, up to 7 days back** (an owner setting; 0 = today only); a saved day is locked and the owner reopens it. The mill's page lists the days not saved yet. The day's parts follow the paper: **NMR** men and women with a rate per head (women 1 × 350 + men 6 × 600 = 3,950), **Production** cutting, size, lengths × pieces and the CFT as written (optional until counted; never worked out by the app), **Incoming loading** vehicle, name, weight, wood and the transit permit or bill number, **Outgoing loading** vehicle, item, CFT or weight, bill number and an optional sale rate, **Expenditure** item, quantity and amount, and **Tea**. The **Week** page is the register: tap a box to mark P → ½ → A, tap a day to mark everyone present, pay by group with subtotals, the outside-labour row and the **weekly abstract** (wages + NMR + expenses + tea; the paper's week gives 29,960). The PDF holds the whole register.
- **Profit or loss of each mill (3.19, owner and accountant):** for a week or a month, sales (outgoing loads at their sale rate, or the cash of a cash sale) minus costs (wood bought at its rate, wages from the attendance, NMR, expenses, tea, the Expenses page and the mill's vehicles), each cost with its entries, biggest first, a **Why** list (biggest costs, the change from the last period) and **Check first** (loads without a rate are listed, never guessed). With the yard's stock value written at both ends of the period, the **profit after stock**, as in a sawmill's working account. Each mill's card shows this week's result. PDF and WhatsApp.
- **Mill side (3.16):** one app, two sides. A **Loads | Mill** switch for people who use both; Mill staff logins open straight on the Mill side. The Mill side covers the business's own saw mills and local transport:
  - **Attendance sheet:** the supervisor marks every mill worker once a day with one tap (P, ½, A; OT and a note on the name), and sees the week. The owner corrects earlier days.
  - **Vehicles:** the owner adds each van or lorry and names the one person who updates it. That person enters the day's trips (from, to, what for, km readings) and the money given to the driver. Vehicle fuel and repairs are the owner's.
  - **Expenses:** mill staff enter what they spend today and see only their own entries. The owner and the accountant see everything and add monthly expenses for any date.
  - **Mill summary:** by week or month, money by kind and by vehicle, trips and km, the workers' days, Excel download. The owner's **Updates** start with the week's attendance exceptions only (leaves, half days, OT), for staff and mill workers.
  - The app now loads a newer version by itself when one is published.
- **Excel (3.26):** every important PDF has an Excel button next to it (load owner copy, staff sheet, profit or loss), the ledgers and the Excel screen download Excel too. Every file has the same look: company name, title, bold green headings, rupees and real dates, and amounts and totals as live formulas, so a change made in Excel adds up again. The Excel screen adds a **Sales register** (each bill with taxable value, CGST, SGST, IGST and total) for the accountant. Who sees money is unchanged.
- **Also:** an "Ask location" WhatsApp message to the driver, an Excel export (one sheet per kind of record, money sheets only for money users), and the team, permissions and settings screens.

## Who sees what

Aditya and Bharat are both owners (3.18: each can have his own owner login, made in More → Team). The rules are enforced **inside the database** (row-level security, triggers and per-person permission flags), not just on the screen: money is never sent to a staff phone.

| | Owner | Accountant | Staff |
|---|:---:|:---:|:---:|
| Planning and Truck fixed | ✓ | | never |
| Add trucks, sawmills, wood items, weigh slips, loading PDF | ✓ | ✓ | ✓ |
| Piece tally | ✓ | ✓ | |
| Transporter on a truck | ✓ | | |
| Enter sawmill rates and item rates | ✓ | view only | never |
| Enter freight and other charges, receipts | ✓ | view only | never |
| Bills, payments, balances | ✓ | ✓ | never |
| Updates and history (money entries and messages) | ✓ | ✓ | send a short update only |
| Complete a load (last step, with a note) | ✓ | | |
| Money entries in the history | ✓ | ✓ | never |
| Mark own attendance, places visited, day-end note (today only) | | ✓ | ✓ |
| Everyone's attendance, holidays, overtime, weekly targets, corrections | ✓ | | never (own days only) |
| Mill side: vehicles, expenses, Mill summary | ✓ | ✓ (fuel and repairs: owner) | Mill staff: today's entries, own expenses only |
| Mill workers' attendance sheet | ✓ | | the supervisor (today only) |
| Mills App day book (production, loads in and out, cash book, suppliers, weekly pay) | ✓ every mill | ✓ every mill | Mill staff: their own mill only, today only |
| GST on sawmill bills; freight paid by party | ✓ | view / bills and payments | never |
| Make logins, set passwords, approve a forgotten password | ✓ | | |
| Team, permissions, settings | ✓ | | |

## Piece tally: how CFT is worked out

The formula comes straight from the owner's Excel workbook:

> **CFT = thickness (in) × width (in) × length (ft) × pieces ÷ 144**  ·  CBM = CFT ÷ 35.3147

- **Grid:** size Small, Medium, Large or all, and thickness 1", 1.5" or 2". Lengths run 1'6" to 8'6" in 3-inch steps, written the paper way (so "2.3" means 2 ft 3 in). Widths run 4" to 11". The grid size can be changed in Settings.
- **Sizes for every wood:** Small 1'6"–2'9", Medium 3'0"–4'9", Large 5'0" and up.
- **Rounding:** none inside the calculation. Totals are shown to 2 decimals.
- **Checked against the workbook:** typing the workbook's counts into the app gives the same figures to the cent. One sheet comes to 36.91 CFT and 477 pieces. The whole truck comes to **1,350.00 CFT (38.23 CBM) and 8,245 pieces**: Small 621.46, Medium 646.25 and Large 82.29 CFT.
- **Workbook mistakes not copied:** in the workbook, 1-inch pieces 9 ft or longer were calculated as 1.5 inch, and 3-inch widths were left out of the piece count. The app does neither.

More in [docs/CFT_TALLY.md](docs/CFT_TALLY.md).

## Screenshots

All screenshots use the demo's sample data.

**Owner**

| | | |
|:---:|:---:|:---:|
| <img src="docs/screenshots/owner-dashboard.jpg" width="250" alt="Owner dashboard with loads by stage, freight this month, money to collect and pay"> | <img src="docs/screenshots/owner-freight.jpg" width="250" alt="Freight and hamali entered on a truck by the owner"> | <img src="docs/screenshots/owner-rate-cards.jpg" width="250" alt="A sawmill's rate card with Small, Medium and Large rates"> |
| Dashboard: stages, freight, money to collect and pay | Freight and charges on a truck | Sawmill rate cards |
| <img src="docs/screenshots/owner-rate.jpg" width="250" alt="Purchase rate set on a wood item: 700 CFT at 350 rupees"> | <img src="docs/screenshots/owner-expenses.jpg" width="250" alt="Expenses for the month by category"> | <img src="docs/screenshots/owner-rate-history.jpg" width="250" alt="Rate history with who changed it and when"> |
| Rate on each wood item | Expenses for the month | Rate history: old rates are kept |

**Staff**

| | | |
|:---:|:---:|:---:|
| <img src="docs/screenshots/staff-home.jpg" width="250" alt="Staff home screen: a big Add Truck button, no Planning, no money"> | <img src="docs/screenshots/staff-register-photo.jpg" width="250" alt="Add Truck: red warning that the driver photo with truck is mandatory; licence and C-Book Not Provided"> | <img src="docs/screenshots/add-sawmill.jpg" width="250" alt="Add sawmill: only the party name and the owner's name"> |
| Home: Add Truck, no Planning, no money | Driver photo is compulsory | Add sawmill: two fields |
| <img src="docs/screenshots/staff-next-step.jpg" width="250" alt="One big next-step button on the truck: Add sawmill"> | <img src="docs/screenshots/add-wood-item.jpg" width="250" alt="Add wood item: wood type, item description, Load for Rajasthan or Others, quantity, unit"> | <img src="docs/screenshots/staff-sawmills.jpg" width="250" alt="One truck with two sawmills and three wood items"> |
| One big next-step button | Add wood item | Two sawmills, three wood items |
| <img src="docs/screenshots/staff-weigh-slips.jpg" width="250" alt="Weigh slips: one section per sawmill"> | <img src="docs/screenshots/staff-pdf-button.jpg" width="250" alt="Loading document preview with the driver photo and the wood by sawmill and size, and the Export Staff PDF button"> | <img src="docs/screenshots/staff-send-update.jpg" width="250" alt="Staff send a short update to the office; no history list"> |
| A weigh slip per sawmill | Loading document preview and PDF | Send an update (no history for staff) |

**Piece tally and accountant**

| | | |
|:---:|:---:|:---:|
| <img src="docs/screenshots/tally-size.jpg" width="250" alt="Piece tally with Small chosen: only the Small lengths 1'6 to 2'9 are shown"> | <img src="docs/screenshots/tally-grid.jpg" width="250" alt="Piece tally grid: lengths down, widths across, with +1 +5 +10 buttons"> | <img src="docs/screenshots/tally-summary.jpg" width="250" alt="Tally totals: pieces and CFT by size and thickness, CBM"> |
| Pick a size: only its lengths | Tally grid, as on paper | Totals by size and thickness |
| <img src="docs/screenshots/load-with-tally.jpg" width="250" alt="Small, Medium and Large items made from a tally on the load page"> | | |
| Small / Medium / Large items from the tally | | |
| <img src="docs/screenshots/accountant-red-flags.jpg" width="250" alt="Accountant sees a load in red: a major change since she last checked"> | <img src="docs/screenshots/accountant-history.jpg" width="250" alt="Red history entries with who, when and what"> | <img src="docs/screenshots/accountant-billing.jpg" width="250" alt="Accountant creates a bill and records a part payment"> |
| Changes since she last looked | Who, when, what | Bill and part payment |

**Loading PDF (no money in it)**

<img src="docs/screenshots/staff-pdf.jpg" width="640" alt="TRUCK LOADING / DISPATCH DETAILS PDF: Sl. No., Saw Mill Name, Name of Product, Size, Quantity, Unit; driver, truck and weigh-slip details; signature lines">

## How it is built

| Part | What |
|---|---|
| App | One HTML file ([app/index.html](app/index.html)): plain JavaScript and CSS, phone-first, no build step. Uses supabase-js, plus jsPDF and ExcelJS (loaded only when a PDF or Excel file is made). |
| Database | Supabase Postgres ([supabase/schema.sql](supabase/schema.sql)). The rules live in the database: row-level security on every table, per-person permission flags (`plan`, `finance`, `rates`, `expenses`, `people`), triggers for stage rules, the CFT calculation and history, and views that return blank money columns to staff. |
| Files | Supabase Storage, private bucket. Expense receipts can only be opened by money users. |
| Logins | Supabase Auth. Staff sign in with their phone number. The [team-admin](supabase/functions/team-admin/index.ts) Edge Function lets the owner create logins and reset passwords without exposing the service key. |
| Demo | The real app page with an in-browser stand-in for the database ([demo/demo_backend.js](demo/demo_backend.js)) that copies the same rules. The sample data is made by running every step through the real database as the owner, the accountant and 10 staff. |

## Tests

| Suite | Checks | What it proves |
|---|---:|---|
| [tests/db/test_db_v3.py](tests/db/test_db_v3.py) | 194 | Each person's rights, run as that person (staff get no money, Planning or receipts), stage rules, driver photo, weigh slips, rate history, history and red flags |
| [tests/db/test_db_tally.py](tests/db/test_db_tally.py) | 52 | Piece tally against the owner's workbook counts (1,350.00 CFT), size bands, locks after Loaded, who can see tallies |
| [tests/db/test_db_attendance.py](tests/db/test_db_attendance.py) | 47 | Staff attendance and daily updates: own day only, today only, overtime and holidays by the owner, change history |
| [tests/db/test_db_mill.py](tests/db/test_db_mill.py) | 78 | The Mill side: the supervisor's sheet, vehicles and their keeper, fuel by the owner, mill staff see only their own expenses, history |
| [tests/db/test_db_316.py](tests/db/test_db_316.py) | 18 | 3.16.1: a truck that has left and a cancelled load are locked for staff (sawmills and wood items too) |
| [tests/db/test_db_319.py](tests/db/test_db_319.py) | 52 | 3.19: earlier unsaved days up to the owner's number of days, a saved day locked, holidays, vehicles still today only; NMR rate maths; production without CFT and with lengths; permits, expenditure items, sale value; stock values for the owner and accountant only |
| [tests/db/test_db_318.py](tests/db/test_db_318.py) | 79 | 3.18: a mill login sees only its mill; forgot password (code once, 30 minutes, 5 tries); freight paid by; bill GST; sawmill GST in the amount owed; the day book closes only when all five parts are done |
| [tests/e2e/test_app_excel.py](tests/e2e/test_app_excel.py) | 26 | 3.26 Excel files: owner copy and staff sheet of a load (same figures as the app, no money on the staff sheet), sale bill with CGST/SGST, the Sales register (IGST, typed GST kept), and LibreOffice working the formulas out again after a change. Needs LibreOffice (`soffice`). |
| [tests/e2e/test_app_319.py](tests/e2e/test_app_319.py) | 38 | 3.19 in Chrome: Mani fills an earlier day from the register and saves it; locked after saving; the week of 29 Nov – 5 Dec gives the paper's 12,050 / 10,050 / 29,960; tap-to-mark; the profit or loss, Why, Check first, stock; Mill staff kept out of it |
| [tests/e2e/test_app_318.py](tests/e2e/test_app_318.py) | 67 | 3.18 in Chrome at phone size: opening page and the two sign-ins, forgot password end to end, the day book, weekly pay, suppliers, cash book, the other mill out of reach, GST and freight on a load |
| [tests/e2e/test_app_v3.py](tests/e2e/test_app_v3.py) | 191 | The real page in Chrome at phone size: the 10 acceptance tests of the requirements, the owner's changes, PDF text, an API leak probe as staff, two devices, attendance, the Mill side, sign out |
| [tests/e2e/test_app_tally.py](tests/e2e/test_app_tally.py) | 39 | Tally screen (office only), size picker, totals, PDF and Excel output, history wording |
| [demo/test_demo.py](demo/test_demo.py) | 118 | The demo page, the screenshots above and the walkthrough |
| [tests/e2e/qa_click_everything.py](tests/e2e/qa_click_everything.py) | all screens | Signs in as each kind of login (owner, accountant, staff, mill supervisor, van, mill staff) and taps every button on every screen they can reach: notes JavaScript errors, failed server calls, buttons that do nothing, forms that fail, "undefined"/"NaN" on screen, pages wider than the phone |
| [tests/e2e/qa_numbers.py](tests/e2e/qa_numbers.py) | 24 | Every total on the owner's, accountant's and supervisor's screens compared with the same total worked out in the database |

**Running the tests.** You need PostgreSQL 16, Python 3.11+, Google Chrome and Node (npm):

```bash
pip install -r tests/requirements.txt   # uses your installed Chrome (TT_CHROME to point at it)
bash tests/fetch_vendor.sh            # browser libraries the app loads from its CDNs
# Postgres on socket /tmp, port 54329 by default (PGHOST / PGPORT / TT_DSN to change)
for t in v3 tally attendance mill 316 318 319; do python tests/db/test_db_$t.py; done
python tests/e2e/test_app_v3.py && python tests/e2e/test_app_tally.py && python tests/e2e/test_app_318.py && python tests/e2e/test_app_319.py && python tests/e2e/test_app_excel.py
python tests/e2e/qa_click_everything.py && python tests/e2e/qa_numbers.py   # the full click-through (about 35 minutes)
```

Each suite rebuilds a local database from `supabase/schema.sql`, using a small stand-in for Supabase's `auth` and `storage` schemas ([tests/db/00_supabase_shim.sql](tests/db/00_supabase_shim.sql)).

## Running your own copy

1. Create a Supabase project. In the SQL Editor, run [supabase/schema.sql](supabase/schema.sql).
2. Deploy [supabase/functions/team-admin](supabase/functions/team-admin/index.ts) with JWT verification on.
3. In `app/index.html`, set `SUPABASE_URL` and `SUPABASE_KEY` to your project's URL and anon key. Then serve the file from any static host.
4. Add the first user in Supabase → Authentication. The first login becomes the owner, and the owner adds everyone else from More → Team.

## How the project went

| Date (2026) | Version | What changed |
|---|---|---|
| 23 Nov | Spec | Field interviews: how wood is counted, tallied and loaded. The first calculation and process spec. |
| 24 Nov | 1.0–1.3 | First live app after the owner's call: lorry trips, one shared database, per-person red "edited" flags. Then cost rules for the accountant, photos on each lorry, owner-only prices. |
| 25 Nov | 1.4 | Exact time and status on every change; invoice and e-way bill numbers. |
| 26 Nov | 2.0–2.1 | Loads with stages from Planning to Delivered, sawmill lines, billing, payments, balances and one history. Demo with sample data and the walkthrough. Kata net weight, Ask location, new look. |
| 26 Nov | 3.0–3.2 | Full requirements: permissions enforced in the database, one owner login, sawmills with several wood items, compulsory driver photo, Under loading on arrival, a weigh slip per sawmill, the staff PDF, rate cards with history, freight and expenses. |
| 26 Nov | 3.3 | Piece tally from the owner's Excel workbook, with sizes for every wood. |
| 27 Nov | Live | Database update and login service deployed, checked on the live database, trial logins for the owner, accountant and staff. |
| 30 Nov | 3.4 | Simpler after the owner's review: Add Truck, nothing at the top right, no reason boxes (one completion note at the end), no CFT capacity, transporter on the owner login only, Add sawmill with just the party name and owner name, piece tally in the office with a size picker. |
| 30 Nov | 3.5 | The owner's second review: no "Going to load" (a truck starts at Under loading), a Completed step for the owner with one note, a big next-step button for staff, a shorter wood item form, the loading PDF with the driver photo, sawmill-by-size rows, an on-screen preview and an owner copy with rates, and updates for the owner and accountant only, major changes only. |
| 30 Nov | 3.6 | Updates list only money entries and messages: rates, freight and charges, bills, payments, staff updates and the Completed note. The size list gets "Other", which opens the box for the size or shape. |
| 4 Dec | 3.16.1 | Full check of the app (every screen and button for every kind of login, every total against the database). Fixed: Sign out did nothing when the server could not sign out (and it signed out the other phone on the shared owner login); error messages covered buttons for 6 seconds; staff could still change the sawmills and wood items of a truck that had left, and bring back a cancelled load (now refused by the database, 020); double taps on attendance; clearer message when a login has ended. |
| 5 Dec | 3.17 | Installable app: Install app button on Android and laptops, Add to Home Screen help on iPhone, opens from its own icon and without signal (sw.js keeps the app page and its libraries; the database is never stored by it). Laptop and tablet layout: side menu, the loads list beside the open load, loads in columns, updates beside the home screen. Phones unchanged. New app icon (T inside A). |
| 5 Dec | 3.17.1 | New logo everywhere: green A with a white T and an orange sun, the name ADITYA TRADERS under it (the logo is the mark and the name only). "From sawmills to markets" is shown apart from it on the login page and the laptop side menu. New app icons and favicon (the 3.17 favicon tag was broken). The logo is at the top left of the loading document and its PDF. |
| 7 Dec | 3.22 | The party's name and number on the bill (owner and accountant): the Billing card and the bill form show "Billed to" with the party's name, city, phone (tap to call) and GSTIN; the loading PDF adds the GSTIN. Staff never see it. No database change. |
| 7 Dec | 3.23 | Party ledger (owner and accountant): each buyer, sawmill and transporter has a Ledger page listing bills, purchases or freight and payments by date with a running balance, an optional date range with opening balance, and a CSV download. The closing balance equals the balance on the Parties page. New "Enter a day's payments" page on Parties: one date and mode, one line per party, all lines saved together or none. No database change. |
| 8 Dec | update 026 | Security: Mills App logins can no longer read or change any Loads data (loads, items, sawmill rows, piece tallies, photos and weigh slips, updates, checked marks) or the lorry-files photo storage; their mill book is unchanged. A new sign-up can no longer become owner when no owner is active: every new login starts as an inactive staff member. No app change. |
| 8 Dec | 3.24 | Staff finish a load with two buttons: Save load and Load completed (the Share on WhatsApp button is gone for staff; Ask location stays). Load completed checks the driver photo and weigh slips, moves the truck to Loaded and opens WhatsApp to the owner's number with the message ready; the message now carries a link that opens the load at its Export PDF button (owner and accountant only). The owner's number is the phone on the owner's login (More → Team). Sending the PDF itself with no tap needs the WhatsApp Business API (later). No database change. |
| 9 Dec | 3.26 | Excel next to every important PDF (owner's request): Owner copy (Excel) and Staff sheet (Excel) on the load page with the same layout as the PDFs; step 5 Export Excel is the owner copy plus the sale bill (taxable value, CGST/SGST or IGST, total, due date, balance), piece tally, expenses, payments, documents and change history; a Sales register sheet on the Excel screen; ledgers download Excel instead of CSV; mill profit or loss gets an Excel button; all other Excel downloads get the same look. Amounts and totals are live formulas (the app's own sums), and a GST amount typed by hand stays as typed. No database change. |
| 8 Dec | 3.25 | Staff see the loading preview again (truck, driver photo, sawmills and wood by size, weigh slips; no party, no mill owner, no money) but still get no PDF. The button next to Save load is now "Change stage to Loaded". When staff tap Save load on a truck whose loading is ready, the app asks "Is the loading finished?" (Yes, change to Loaded / Not yet, just save) so the stage is not forgotten. No database change. |
| 7 Dec | 3.21 | GST on a bill (owner's request): under "Other" the GST can be typed as a percentage or as an amount. A typed amount needs a reason, is kept in the bill's history and is shown on the bill; the taxable value stays the full sale value, and CGST/SGST are half each. Purchase rates keep "Other" as a percentage. Database update 025 (`supabase/migrations/025_bill_gst_typed_amount.sql`, with a rollback file). |
| 7 Dec | 3.20 | The owner's requests for the Loads App: staff logins no longer see the loading document (no preview, no PDF); the owner and accountant keep it. The loading PDF now shows the party's name and phone. When a truck first reaches Loaded, the app opens WhatsApp to the owner's number (the phone on his login in Team) with the truck, driver and wood written; the person taps Send. One alert per load, none after edits; no money and no party in the message. No database change. |
| 6 Dec | 3.19.1 | The owner's complaint: bills were held up because every sawmill needed a weigh slip before the truck could be marked Loaded. Weigh slips are now optional (setting off; the owner can switch it on in Settings); a missing slip shows a grey "Not Uploaded" and no longer counts as a pending document. Database update 024 (setting only). |
| 6 Dec | 3.19 | From the photo of the paper register and the first live day (Mani's five empty steps): mill staff fill or correct earlier days that are not saved, up to 7 days (owner setting); a holiday still shows the parts; NMR men/women × rate; production size and lengths × pieces with CFT optional; permit and bill numbers; expenditure item and quantity; Tea; the Week page as the register with tap-to-mark, groups and the weekly abstract; each mill's profit or loss by week or month with reasons, and the profit after stock. Database update 023 (with 022). |
| 6 Dec | 3.18.1 | A Mill staff login is always for one mill only: Team shows only the two Mill boxes for Mill staff, and the database ignores and clears any other box on such a login (022). Found on the first live day: a Mill staff login given every box saw both mills. |
| 6 Dec | 3.18 | From Krishna's sketches and the owner's call: an opening page with **Loads App** and **Mills App**, each with its own sign-in; logins made by an owner only; forgot password approved by an owner with a 6-digit code. Mills App: one book per mill with the month's dates and a five-part day (attendance, production, incoming, outgoing, cash book), No data and Holiday, Save the day; weekly pay with half days and a fixed OT amount, PDF / WhatsApp / Excel; wood suppliers' advances; each mill login sees only its mill. Loads App: Billing above Freight, freight paid by Aditya Traders or by the party, bills with or without GST (CGST + SGST or IGST), sawmills that give GST bills (owner only). Database update 021. |
| 4 Dec | 3.16 | The Mill side: our own mills, the supervisor's attendance sheet for mill workers, vans and lorries (trips, money to the driver, fuel), mill expenses, a weekly or monthly summary; the Loads / Mill switch; attendance exceptions in the owner's Updates; the app updates itself. Rules in the database (019). |
| 4 Dec | 3.15.1 | The owner has **Attendance** in the menu bar, where staff have My day. |
| 4 Dec | 3.15 | Attendance and daily updates: My day for staff and the accountant (mark, places visited, day-end note, today only); the owner's week grid with holidays, overtime, corrections, weekly targets, change history and an Excel download. Rules in the database. |
| 3 Dec | 3.14 | Add sawmill asks only the party name (the owner name box is gone). The owner and accountant see the mill's saved owner name on the truck; staff see no owner names anywhere, including the loading PDF. |
| 3 Dec | 3.13 | Add wood item follows the owner's design: wood type, item description, then Load for: Rajasthan or Others. Rajasthan shows Small, Medium and Large together and saves one wood item per size filled in; Others needs the description (for example firewood, round or square cutting) and one quantity. |
| 3 Dec | 3.12 | The owner's answers: staff stop at Loaded (enforced in the database) and see only Under loading and Loaded, for 30 days; staff home is Add Truck, trucks under loading and loaded trucks only; mill phone numbers and owner names never reach staff phones (new `sawmill_contacts` table, office only), and buyers and transporters are office only; the owner and accountant search a mill and see its loads by date; no kata net weight boxes (slip photos only); the loading PDF loses the consignor/consignee blocks, destination and the signature boxes, and ends with the driver photo and every weigh slip photo. Names shown as Owner and Accountant. |
| 30 Nov | 3.11 | The driver photo has Take photo (camera) and Upload (from the phone), on the Add Truck form and on the truck's page. |
| 30 Nov | 3.9–3.10 | Live database at 3.8 and the app put live. Update search box also on Home and in each load's Updates and history. Every update is labelled with the truck number and the sawmill (party) it is about. Live data cleared again for a fresh start (17:08). |
| 30 Nov | 3.8 | Several item descriptions on one wood item, each with its pieces. Save load button. From In transit on, the owner uploads the final weigh slip (owner and accountant only, enforced in the database) and exports the load as the owner-copy PDF (with the slip on the last page) or one-load Excel. Deleting a load also removes its photos from the file storage. |
| 30 Nov | 3.7 | Every wood item has an Item description box under Size (needed when the size is Other). The Updates screen has a search by truck number or mill name, and rate cards show the sawmill and size. |

Design notes: [docs/DESIGN.md](docs/DESIGN.md).

## Still to confirm with the owner

- **Loading PDF:** HSN, GSTIN, e-way bill number, receiver signature.
- **Piece tally:** whether a saved tally should replace staff's quantities for that wood, and whether a separate screen of trucks waiting for the final count is wanted (most counts are done on paper and in Excel today).
- **Weigh slips:** which weights to record, and whether a separate final slip for the whole truck is needed.
- **Rates:** whether each wood is priced per CFT, CBM, ton or piece.
- **Shared charges:** how freight is split between sawmills.
- **Corrections:** whether staff may change entries after a truck is Loaded.
- **Thickness:** whether other thicknesses are bought besides 1", 1.5" and 2".
- **Freight paid by the party (3.18):** whether it should reduce what the buyer owes on the bill (asked to the accountant; today it is only recorded).
- **GST (3.18):** the rate for each bill and each sawmill is chosen by the owner or accountant (the app does not decide which rate applies to which wood); whether the GSTIN prints on the bill.
- **Mills App:** the production formula some mills use (production CFT is typed for now; the paper's 2×2 line, 35.806 or 38.806, does not match t × w × L × pieces / 144 = 38.03), the full workers list and the vehicle numbers.
- **Mills App (3.19):** how many days back mill staff may fill (7 to start); the names of the two wage groups; whether worker advances are taken from the weekly pay (the Code on Wages registers have a column for advances and deductions); who sets the sale rate of outgoing loads; whether outgoing loads to Aditya Traders' own trucks count as the mill's sales; whether NMR and tea are always paid from the mill cash.
- **Later:** a cleaned-up Excel tally template for the sawmills.

## Repository layout

```
app/index.html                   the app (same file as the live site)
supabase/schema.sql              the whole database (version 3.8)
supabase/functions/team-admin/   login service (Edge Function)
demo/                            in-browser demo backend, sample-data maker, demo, walkthrough and README picture builders
tests/                           database and browser tests, shared settings, Supabase stand-in
docs/                            design notes, CFT tally notes, screenshots
```

---

© 2026 Krishna Sai Pentakota. Built for Aditya Traders and shared as a portfolio project. All names, sawmills, parties, rates and amounts in the demo and screenshots are invented sample values.
