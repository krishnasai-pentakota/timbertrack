"""Builds the stage-by-stage walkthrough page (out/guide.html) for app 3.19 from the demo screenshots.
Run test_demo.py first (it writes shots/*.png and shots/staff_loading_details.pdf)."""
import html, os, subprocess
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
SHOTS = os.path.join(HERE, "shots"); GDIR = os.path.join(HERE, "out", "guide")
os.makedirs(GDIR, exist_ok=True)
for f in os.listdir(GDIR): os.remove(os.path.join(GDIR, f))

# First page of the staff PDF, as a picture for the guide.
subprocess.run(["pdftoppm", "-png", "-r", "110", "-f", "1", "-l", "1", "-singlefile",
                os.path.join(SHOTS, "staff_loading_details.pdf"), os.path.join(SHOTS, "50_staff_pdf_page")], check=True)
# Its last page: the photos at the end (driver with truck, then each weigh slip)
from pypdf import PdfReader
_n = len(PdfReader(os.path.join(SHOTS, "staff_loading_details.pdf")).pages)
subprocess.run(["pdftoppm", "-png", "-r", "110", "-f", str(_n), "-l", str(_n), "-singlefile",
                os.path.join(SHOTS, "staff_loading_details.pdf"), os.path.join(SHOTS, "50b_staff_pdf_photos")], check=True)

# (title, sample count, who, steps, rules, [(image, caption)])
SECTIONS = [
 ("Home screen", None, "Everyone. Money tiles only on the owner and accountant logins",
  ["Staff: a big + Add Truck button, then the trucks Under loading, then the trucks Loaded in the last 30 days. Nothing else.",
   "Owner and accountant: quick actions at the top (the owner also has New load for planning) and the counts of loads at every stage. Tap a tile to see those loads.",
   "Owner and accountant: a red bar shows loads with a major change by someone else since you last checked. Amber bar: trucks or sawmills still missing a document."],
  ["Staff do not see Planning, Truck fixed, In transit, Delivered, Completed, freight, expenses, rates, bills, payments, mill phone numbers or owner names, or any updates and history. The database does not send these to staff phones at all.",
   "A truck that has left still shows as Loaded (purple) on the staff list for 30 days, then drops off."],
  [("00_login", "Opening page: Loads App or Mills App, each with its own sign-in"),
   ("01_owner_home", "Owner login: quick actions, loads to check, pending documents"),
   ("02_owner_home_tiles", "Owner: loads by stage, freight and expenses this month, money to collect and pay"),
   ("20_staff_home", "Staff (Ravi): Add Truck, Under loading and Loaded only")]),
 ("1 · Planning", 5, "Owner login only",
  ["Tap New load. Choose the buyer, destination and truck size.",
   "Check which sawmills have wood: More → Mills → Ask mills about loads (ready WhatsApp message to each mill)."],
  ["Planning loads and their history are never shown to staff."],
  [("10_list_planning", "Loads in Planning"), ("11_load_planning", "A load in Planning")]),
 ("2 · Truck fixed", 5, "Owner login only",
  ["Edit the load: truck number, driver and transporter (the transporter is on the owner login only). Move to Truck fixed.",
   "Freight is entered on the owner login under Freight and expenses."],
  ["The app refuses to leave Planning without a truck number."],
  [("10_list_truck_fixed", "Loads with a truck fixed"), ("11_load_truck_fixed", "Truck and driver details")]),
 ("3 · Under loading: add the truck", 11, "Staff (or owner)",
  ["Tap Add Truck. Enter the date, truck number, capacity (30 or 35 ton), driver name and phone. The truck starts at Under loading (there is no “Going to load” step).",
   "Photo of the driver standing beside the truck: tap Take photo to use the camera, or Upload to pick a photo already on the phone. This is compulsory.",
   "Driving licence and C-Book are optional. When missing they show “Not Provided” in grey and do not stop you.",
   "Then follow the one big orange button. It always says the next thing to do: Add sawmill → Add wood item → Loading done at the sawmill (with its weigh slip, if there is one) → Truck Loaded.",
   "Add sawmill: type the name everyone uses for it (the party name) or pick a saved one. That is the only box; the office keeps the mill's owner name and phone on the Mills page. A new name is saved for next time. The time the truck is at that sawmill is recorded.",
   "Add wood item: wood type, then Item description, then Load for: Rajasthan or Others.",
   "Rajasthan: Small, Medium and Large boxes appear together. Fill in the quantities the mill worked out (only the sizes in this load) and tap Add item once: the app saves one wood item for each size. A description is optional for Rajasthan.",
   "Others: no sizes. Write what it is in Item description, for example “Firewood – round cutting”, with the number of pieces if you count them, then the quantity. Tap + Add description for each different size in the same item (× removes a line); the load shows each line and the total pieces.",
   "Unit: CFT, CBM, RFT, SFT, Tons or Pieces.",
   "Save load (left of Share on WhatsApp) checks that everything reached the office and goes back to the loads list. Every entry is already saved the moment it is added; Save load just confirms it.",
   "Owner login: set the purchase rate on each wood item. The sawmill's rate card for that date is suggested."],
  ["Without the driver photo the app shows a red “Driver photo with truck is mandatory.” and does not save.",
   "One truck = one trip, however many sawmills. A truck can also take its full load at a single sawmill.",
   "Staff never see rates or amounts.",
   "Staff never see a mill's owner name or phone number. The owner and accountant see the saved owner name on each sawmill of the truck."],
  [("21_register_missing_photo", "No photo yet: red warning, photo box highlighted, licence and C-Book “Not Provided”"),
   ("21c_staff_next_step", "The big next-step button: here, Add sawmill"),
   ("21b_add_sawmill", "Add sawmill: only the party name"),
   ("22a_add_wood_item", "Load for Others: two descriptions, each with its pieces"),
   ("22b_rajasthan_sizes", "Load for Rajasthan: Small, Medium and Large at once"),
   ("22_staff_sawmills", "Ravi's truck: two sawmills, four wood items, each description with its pieces"),
   ("22d_staff_save_load", "Save load, left of Share on WhatsApp"),
   ("10_list_under_loading", "Trucks being loaded"),
   ("11b_load_under_loading_mills", "Owner's view: wood items with purchase rate and amount")]),
 ("Piece tally: CFT from the piece count", None, "Office (owner or accountant), from the paper tally sheet. Staff do not see the piece tally",
  ["On a sawmill, tap + Piece tally. Mango is chosen. Pick the size (Small, Medium, Large or All sizes) and the thickness: 1\", 1.5\" or 2\". Choosing Small shows only the Small lengths.",
   "Each row is a length (1'6\" to 8'6\", with the paper style under it: 2.3 = 2'3\"), each column a width (4\" to 11\"). Type the count from the paper, or tap a box and use +1 / +5 / +10.",
   "The total updates as you type: pieces and CFT for Small, Medium and Large, and the CBM.",
   "Save: the app makes the Small, Medium and Large wood items for that sawmill, in CFT, with the piece count. To change them, open the tally again.",
   "Not compulsory: most trucks are counted on paper and worked out in the Excel template."],
  ["CFT = thickness × width × length × pieces ÷ 144, exactly as in the owner's Excel workbook. Checked against it: every sheet gives the same total, and the full truck comes to 1,350.00 CFT.",
   "Sizes for every wood: Small 1'6\" to 2'9\", Medium 3'0\" to 4'9\", Large 5'0\" and up.",
   "Counts stay on the phone if the signal drops before saving. After Loaded the tally is locked."],
  [("27_tally_screen", "New tally: wood, size, thickness, grid of length × width"), ("27b_tally_small_only", "Small chosen: only the Small lengths, 1'6\" to 2'9\""), ("28_tally_grid", "Counts typed from the paper (the workbook's sheet 1-1)"),
   ("29_tally_summary", "Total: 477 pieces, 36.91 CFT, split by size"), ("30_load_with_tally", "Saved: the tally and its Small / Medium / Large items"),
   ("19b_sample_tally_summary", "A sample truck's tally")]),
 ("5 · Loading done and weigh slip at each sawmill", 5, "Staff",
  ["When loading finishes at a sawmill, tap the big button “Loading done at …” (or Loading done here + weigh slip on that sawmill). Add the photo of that sawmill's weigh slip if there is one: slips are optional (owner, 6 Dec 2026), so the truck and the bill never wait for them. There is no net weight box: the slip photo is the record.",
   "Each sawmill has its own weigh-slip box. A second slip for the same sawmill can be added.",
   "When every sawmill is done, the big button says Truck Loaded. That is the end of the staff's work on this truck (“Loading completed”)."],
  ["Weigh slips are optional. A missing slip shows a grey “Not Uploaded”. The owner can make them compulsory in Settings (then Loaded waits for every sawmill's slip).",
   "Staff stop at Loaded: the database does not let a staff login move a truck to In transit or change a truck that has left.",
   "A slip is always linked to its own sawmill, so it cannot be filed under another one."],
  [("23_weigh_slips", "Weigh slips: one section per sawmill"),
   ("24_staff_after_loading", "Ravi's truck is Loaded: loading completed"),
   ("10_list_loaded", "Loaded trucks")]),
 ("Loading document (PDF)", None, "Staff and owner",
  ["The load page shows a preview of the document as soon as the wood items are in. Tap Export Staff PDF for the printable A4 file: TRUCK LOADING / DISPATCH DETAILS.",
   "It opens with the truck details: load reference, dates, truck number, capacity and driver. (No consignor or consignee blocks, no kata net weight, no destination.)",
   "The whole load, sawmill by sawmill: each sawmill once, with its wood in Small → Medium → Large order. Columns: Sl. No. · Saw Mill Name · Name of Product · Size · Quantity · Unit.",
   "Owner login: a second button, Owner copy with rates, gives the same document with a Rate and Amount column and the purchase amount.",
   "Item descriptions are listed under the wood, each with its pieces.",
   "Then quantity by unit, weigh slips and remarks, and Prepared by (name and time).",
   "At the end: the photo of the driver beside the truck, then every weigh slip photo, sawmill by sawmill, two to a row."],
  ["The staff PDF never has rates, amounts, GST, freight, bank or payment details. It is not a tax invoice. The only piece counts are the ones written in the item descriptions.",
   "Still to confirm with the owner: HSN, GSTIN, e-way bill number and signature lines on this PDF."],
  [("25_staff_pdf_button", "Preview and Export Staff PDF on the load page"), ("50_staff_pdf_page", "The PDF for Ravi's truck (page 1)"),
   ("50b_staff_pdf_photos", "The photos at the end: driver with truck, then the weigh slips")]),
 ("6 · In transit", 6, "Owner or accountant move the stage and enter the e-way bill",
  ["Owner or accountant: move to In transit. Tap Ask location to send the driver a ready WhatsApp message asking for his live location.",
   "Owner and accountant: from In transit on, the load has a card 5 · Final weigh slip and export. The owner uploads the final weighbridge slip (photo or PDF, more than one if needed). Export PDF gives the owner copy with rates and amounts, with the final slip on the last page; Export Excel gives this one load's workbook.",
   "Staff still see this truck as Loaded and can send a short update (e.g. “crossed Nagpur”) from the load page. The owner and accountant see it; staff do not see updates or history."],
  ["Only the owner uploads the final weigh slip. The owner and the accountant see it and export; staff do not get the card or the slip (the database does not send it to them)."],
  [("10_list_in_transit", "Trucks on the road"), ("11_load_in_transit", "A truck in transit"), ("46_final_slip_export", "Owner: final weigh slip and export"), ("26_staff_send_update", "Staff: send an update to the office"),
   ("11b_load_in_transit_slips", "Its weigh slips, one per sawmill")]),
 ("7 · Delivered, Completed and billing", 20, "Owner or accountant mark Delivered · the owner completes · the accountant bills",
  ["When the party confirms unloading: Delivered. The bill status becomes Ready to bill.",
   "Owner login only: Complete (approve) is the last step, with one optional note. The load then shows who completed it, when, and the note.",
   "Accountant: + Create bill (invoice number and date, sale quantity, rate, GST amount, credit days), then record payments."],
  ["Bill status moves by itself: Ready to bill → Billed → Payment pending (part paid or overdue) → Paid. Completed loads bill the same way.",
   "GST in the sample is ₹0. The rate is for the accountant to confirm."],
  [("10_list_completed", "Completed loads (5)"), ("12_list_ready_to_bill", "Ready to bill (5)"), ("12_list_payment_pending", "Payment pending (5)"), ("12_list_paid", "Paid (5)"),
   ("45_completed_note", "Completed: who, when and the note"), ("13_load_payment_pending", "A part-paid bill"), ("31_accountant_billing", "The accountant bills a load and records a part payment")]),
 ("Freight and expenses", None, "Entered on the owner login only · Accountant can view",
  ["On a load: + Add expense. Choose the category (Truck Freight, Fuel, Toll, Hamali / Loading, Unloading, Weighbridge Charges, Other Travel Expenses), amount, who was paid, and the sawmill if it belongs to one. Add the receipt photo if there is one.",
   "More → Expenses shows the month by category and trip by trip."],
  ["Shared charges are not split between sawmills automatically.",
   "Receipts can only be opened on the owner and accountant logins."],
  [("14_expenses", "Expenses for the month"), ("40_owner_money_on_truck", "Freight and hamali on Ravi's truck"),
   ("11b_load_delivered_money", "Expenses on a delivered load")]),
 ("Sawmill rates", None, "Entered on the owner login only · Accountant can view",
  ["More → Sawmill rates. Choose a sawmill and tap + New rate: wood type, size, unit, rate and the date it starts.",
   "On a load, the rate in force on the load date is suggested for each wood item."],
  ["A new rate never changes rates already saved on past loads. The old rate stays in the history with who changed it and when."],
  [("15_rates", "A sawmill's current rates and its purchases and payments"), ("15b_rates_history", "Rate history"),
   ("40b_owner_rate_on_item", "Rate set on a wood item: 700 CFT × ₹350")]),
 ("Who changed what: major updates", None, "Owner and accountant only",
  ["Only the major changes are shown: rates (the sawmill's rate for each size, and the rate on each wood item), freight and charges, bills and payments, staff's short updates, and the owner's Completed note.",
   "Each person has their own “checked” point per load. A load nobody has opened yet shows blue; these changes made by others after your check show red.",
   "Open the load: new entries are red in the history, with the exact time, the person and what changed. Tap Mark checked when done. The Updates screen lists them across all loads.",
   "Every update starts with the truck number and the sawmill (party) it is about: a sawmill's rate, charge or payment names that sawmill; freight, bills, notes and Completed name every sawmill on the truck. Rate cards say “Sawmill rates · the sawmill”.",
   "Search: type a truck number (spaces do not matter) or a mill name in the search box on the Updates screen, on Home under Latest updates, or in any load's Updates and history. A truck number shows every update on that truck; a mill name shows that mill's rate cards and payments, its own wood-item rates and charges, and the freight and bills of the trucks that loaded there."],
  ["Everything else (trucks, sawmills, wood items, weigh slips, stage moves) is still recorded and comes out in the Excel export. Nobody can edit or delete the history.",
   "Staff see no updates or history at all; the database does not send it to their phones."],
  [("30_accountant_sees_staff_change", "The accountant opens Ravi's new truck"),
   ("42_accountant_red_flags", "After the owner adds freight and a rate, the accountant sees the load in red"),
   ("42b_accountant_red_history", "The red entries: who, when, what"),
   ("41_owner_updates_after", "Owner's Updates screen"),
   ("18b_updates_search_truck", "Search by truck number"),
   ("18c_updates_search_mill", "Search by mill name: the mill's rate cards by size"),
   ("41b_history_search", "The same search in a load's Updates and history")]),
 ("Mills", None, "Everyone · contacts and loads by date: owner and accountant",
  ["Staff: Mills shows each mill's name and village/area, with a search box. No phone numbers, owner names or buttons; the database does not send mill contacts to staff phones.",
   "Owner and accountant: the same list with the owner name, phone, Call, Edit, + Add mill and Ask mills about loads.",
   "Search a mill name, then tap Loads by date: every load from that mill, newest first, with the truck, wood, size, quantity and whether the weigh slip is in. Pick From and To dates to answer “I sent a load 10 days ago”."],
  ["Balance and payments for a mill stay on the owner and accountant logins (Parties)."],
  [("20b_staff_mills", "Staff: mill names and villages only"), ("17c_owner_mills_search", "Owner: search a mill"), ("17b_mill_history", "A mill's loads by date")]),
 ("Attendance and daily updates", None, "Staff and the accountant mark their own day · the owner sees everyone",
  ["Staff and the accountant: My day (menu bar). Tap Present, Half day or Absent once a day. Home shows a grey reminder until today is marked; it never blocks adding trucks.",
   "Where I went today: + Add place. Pick a saved mill from the list (or type any place) and write what you did there. Add as many places as needed.",
   "Day-end note: what was done and what is pending for tomorrow. My week shows the week Sunday to Saturday and this week's target from the owner.",
   "Today's entries can be changed until midnight. For an earlier day, ask the owner.",
   "Owner: Attendance in the menu bar (or the Attendance today card on Home). One week per screen, Sunday to Saturday, one row per person: P present (green), ½ half day (yellow), A absent (red), H holiday (blue), – not marked (grey). Under each name: days worked, absences and overtime days.",
   "Owner: tap a day to see the places and the day-end note, then Edit this day to correct the mark, add overtime (OT) or a note. Tap a name for that person's week, places, target (Edit) and every change with who made it.",
   "Owner: + Add holiday for festival or closed days; holidays are not counted as absences. Download week (Excel) gives three sheets: Attendance, Places and Notes."],
  ["Staff see only their own days. The database refuses an earlier day from staff, refuses overtime from anyone but the owner, and keeps every change and removal in a history only the owner can read.",
   "No fixed weekly off: a day nobody marked stays grey until the owner corrects it."],
  [("60_staff_home_attendance", "Staff home: today's attendance not marked yet"),
   ("61_staff_my_day", "Ravi's day: Present, this week's target, a mill visit and the day-end note"),
   ("62_owner_attendance_week", "Owner: everyone's week, with today's totals"),
   ("63_owner_attendance_holiday", "An earlier week: the owner's holiday and overtime"),
   ("64_owner_person_week", "One person's week: target, places and the change history")]),
 ("Mills App: each mill's day book like the paper register, the week, profit or loss (3.19)", None, "Owner and accountant: every mill · Mill staff: their own mill only (Kittu: Sabbavaram Mill, Chinna: Ramachandrapuram Mill, Babu: the van)",
  ["Opening page: tap Mills App and sign in. A mill login opens straight on its own mill; the owner and accountant see Our mills (each mill's day, people at work, week's pay, cash in hand) and + Add New Mill. People who use both apps get a Loads | Mill switch.",
   "A mill's page is the month: green ✓ saved, blue H holiday, amber … started but not saved, red ! not filled. Days of the last week that are not saved are listed at the top: the supervisor writes the register on paper and types each day in from it.",
   "The day has five steps, in order: 1 Attendance (P, ½ or A for each worker with one tap; a name for OT or a note; outside labour (NMR): men and women with a rate per head) → 2 Production (cutting, size, lengths × pieces, CFT when counted) → 3 Incoming loading (vehicle, name, weight, wood, permit or bill no., rate) → 4 Outgoing loading (vehicle, item, CFT or weight, bill no., sale rate, cash received) → 5 Cash book (expenses with item and quantity, tea, advances, cash in hand). Tick No data for a part with nothing; a closed mill is saved as a Holiday.",
   "Save the day works only when all five parts are done, with the supervisor's note. An earlier day can be filled while it is not saved, up to 7 days back (the owner can change this in Settings); after saving, only the owner can reopen it.",
   "Week: the register Sunday to Saturday. Tap a box to mark P → ½ → A; tap a day's name to mark everyone present. Pay by group with subtotals, the outside-labour row, and the weekly abstract as on paper: wages + NMR + expenses + tea. Share PDF (the whole register), WhatsApp or Excel.",
   "Profit or loss (owner and accountant): for a week or a month, sales (outgoing loads at the sale rate, or the cash of a cash sale) minus costs (wood bought, wages, NMR, expenses, tea, the Expenses page and the mill's vehicles), biggest first, with Why and Check first (loads without a rate). With the yard's stock value at both ends, the profit after stock.",
   "Wood suppliers: what we gave (advances) and what we got (wood), like a khata. Cash book: every day's money in and out.",
   "Vehicles (unchanged): the van's person adds trips and money given to the driver; the owner adds fuel and repairs. Mill summary by week or month in More."],
  ["The database enforces it: a mill login sees only its own mill (book, workers, suppliers, cash and people). Mill staff fill today and earlier days that are not saved (up to the owner's number of days); a saved day is the owner's to reopen. A day can be saved only when every part is done or marked No data. Stock values and the profit or loss are for the owner and the accountant.",
   "An advance the owner paid directly is kept in the supplier's account but not taken from the mill's cash in hand. Production quantities are typed; no formula is assumed."],
  [("65_owner_mill_home", "Owner: Our mills, + Add New Mill, vehicles"),
   ("65b_mill_month", "A mill's month: saved, holiday, started, not filled"),
   ("65c_day_book", "The day book: five steps, attendance first"),
   ("66_mill_week_pay", "The week like the register: groups, NMR, weekly abstract"),
   ("66c_mill_profit_loss", "Profit or loss of the mill for a week: Why, Check first, sales and costs"),
   ("66d_mill_profit_month", "The same for the month"),
   ("66b_suppliers", "Wood suppliers: advances and wood received"),
   ("69_supervisor_day_book", "Kittu's book: today's cash book"),
   ("69b_supervisor_not_saved", "Kittu's mill: days not saved yet, to fill from the register"),
   ("69c_supervisor_earlier_day", "Filling an earlier day"),
   ("70_van_week", "Babu's van: trips and money by day"),
   ("67_owner_mill_summary", "Mill summary: money, vehicles, workers"),
   ("68_owner_updates_attendance", "Owner's Updates: only leaves, half days and OT")]),
 ("Team and parties", None, "Owner login",
  ["More → Team: only an owner adds people and sets passwords: staff (phone number login), the accountant, Mill staff (choose their mill) and owners (Aditya and Bharat can each have their own owner login).",
   "Forgot password: the person taps Forgot password on the sign-in page; the owner sees the request on Home, taps Approve and reads out the 6-digit code; the person types it with a new password (once, within 30 minutes).",
   "Parties: what to collect from buyers and what to pay sawmills and transporters."],
  [],
  [("16_team", "Team"), ("17_parties_buyers", "Buyers to collect from")]),
]

used = set()
def card(img, cap):
    used.add(img)
    return f'<figure><img src="guide/{img}.jpg" alt="{html.escape(cap)}" loading="lazy"><figcaption>{html.escape(cap)}</figcaption></figure>'

parts = []
for title, n, who, steps, rules, imgs in SECTIONS:
    parts.append(f"""<section><h2>{html.escape(title)}{f' <span class="n">{n} sample loads</span>' if n else ''}</h2>
<p class="who"><b>Who:</b> {html.escape(who)}</p>
<ol>{''.join(f'<li>{html.escape(s)}</li>' for s in steps)}</ol>
{('<ul class="rules">' + ''.join(f'<li>{html.escape(r)}</li>' for r in rules) + '</ul>') if rules else ''}
<div class="shots">{''.join(card(i, c) for i, c in imgs)}</div></section>""")

for img in sorted(used):   # 2x phone screens → 520 px wide JPEGs (shown at 260 px)
    im = Image.open(os.path.join(SHOTS, img + ".png")).convert("RGB")
    if img.startswith("50_"):   # PDF page: keep the printed part (ignore the empty lower half and the page footer)
        from PIL import ImageOps
        top = im.crop((0, 0, im.width, int(im.height * .8)))
        box = ImageOps.invert(top.convert("L")).point(lambda v: 255 if v > 20 else 0).getbbox()
        im = im.crop((max(0, box[0] - 30), max(0, box[1] - 30), min(im.width, box[2] + 30), min(im.height, box[3] + 40)))
    w = 520 if not img.startswith("50_") else 700
    im.resize((w, round(im.height * w / im.width)), Image.LANCZOS).save(os.path.join(GDIR, img + ".jpg"), quality=82, optimize=True)

page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex"><title>Aditya Traders · How each stage works</title>
<style>
body{{margin:0;background:#f4f1ec;color:#1f1a15;font:16px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}}
header{{background:#1b4332;color:#f4f1ec;padding:22px 16px}}header h1{{margin:0 0 4px;font-size:24px}}header p{{margin:0;opacity:.9}}
main{{max-width:1100px;margin:0 auto;padding:12px}}
.try{{background:#f3b733;border-radius:14px;padding:14px 16px;margin:12px 0;display:flex;gap:12px;align-items:center;flex-wrap:wrap}}
.try a{{background:#1b4332;color:#fff;text-decoration:none;font-weight:700;padding:10px 16px;border-radius:10px}}
section{{background:#fff;border:1px solid #e6dfd5;border-radius:14px;padding:16px;margin:14px 0}}
h2{{margin:0 0 6px;font-size:20px}}.n{{font-size:13px;background:#efe9e2;border-radius:999px;padding:2px 9px;vertical-align:middle;color:#5b4a3a}}
.who{{margin:0 0 6px;color:#6d4220}}ol{{margin:6px 0;padding-left:22px}}li{{margin:3px 0}}
.rules{{background:#fdecea;border-radius:10px;padding:8px 10px 8px 28px;color:#7f1d1d;margin:8px 0}}
.shots{{display:flex;gap:14px;overflow-x:auto;padding:8px 2px 4px}}
figure{{margin:0;flex:0 0 260px}}figure img{{width:260px;border-radius:12px;border:1px solid #e6dfd5;display:block;background:#eee}}
figure:has(img[src*="50_"]){{flex-basis:350px}}figure img[src*="50_"]{{width:350px}}
figcaption{{font-size:13.5px;color:#6b6058;margin-top:6px}}
table{{border-collapse:collapse;width:100%;font-size:15px}}td,th{{border-bottom:1px solid #e6dfd5;padding:7px 6px;text-align:left;vertical-align:top}}
footer{{text-align:center;color:#6b6058;font-size:13px;padding:16px}}
</style></head><body>
<header><h1>How each stage works</h1><p>Aditya Traders app 3.19.1 · sample data · who does what at every stage</p></header>
<main>
<div class="try"><span style="flex:1;min-width:200px"><b>Try it yourself.</b> The demo has the same sample loads. Switch between Owner, Accountant and Staff at the top and watch each other's changes turn red.</span><a href="./">Open the demo</a></div>
<section><h2>The people in the sample</h2><table>
<tr><th>Login</th><th>Who</th><th>Can do</th></tr>
<tr><td>Owner</td><td>Owner (one shared login)</td><td>Everything: Planning, Truck fixed, Completed, sawmill rates, freight and other charges, bills, payments, team and settings</td></tr>
<tr><td>Accountant</td><td>Accountant</td><td>Bills, payments and balances, piece tallies, updates (money and messages). Can view rates and expenses but not enter them</td></tr>
<tr><td>Mill staff</td><td>Kittu (mill supervisor), Babu (the van)</td><td>Mill side only: Kittu marks the workers' attendance sheet and adds mill expenses; Babu adds the van's trips and money given to the driver. Today only; only their own expenses</td></tr>
<tr><td>Staff</td><td>Ravi, Suresh, Prasad, Naidu, Kiran, Srinu, Raju, Venkat, Murali, Gopi</td><td>Add trucks, sawmills, wood items, weigh slips, loading PDF, stage moves up to Loaded (following the big next-step button), short updates to the office. Mill names and villages only. No piece tally, no history, and never Planning, Truck fixed, In transit, Delivered, Completed, mill phone numbers or any money</td></tr>
</table><p style="margin:8px 0 0;font-size:14px;color:#6b6058">All names, sawmills, buyers, rates and amounts are invented sample values. The sample was made by running every step as these people through the real database rules over 26 days; the demo moves the dates so the last day is today. Sample photos and weigh slips are placeholder pictures marked SAMPLE.</p></section>
{''.join(parts)}
</main><footer>Aditya Traders · app version 3.19.1 · sample walkthrough</footer></body></html>"""
open(os.path.join(HERE, "out", "guide.html"), "w", encoding="utf-8").write(page)
print("guide built:", len(used), "pictures")
