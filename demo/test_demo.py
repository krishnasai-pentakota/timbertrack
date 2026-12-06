"""Browser test of the DEMO page (app 3.14) + screenshots for the walkthrough guide.
Serves demo2/out on localhost; supabase-js, SheetJS and jsPDF are served from local copies.
Phone-sized screens (390 x 844)."""
import json, os, re, subprocess, sys, time
from pypdf import PdfReader
from playwright.sync_api import sync_playwright, expect
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests"))
from config import SBJS, XLSX, JSPDF, AUTOT, WORKBOOK, CHROME

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out"); SHOTS = os.path.join(HERE, "shots"); os.makedirs(SHOTS, exist_ok=True)
IMG = os.path.join(HERE, "test_assets", "sample_slip.png")       # drawn test pictures marked SAMPLE
DRIVER = os.path.join(HERE, "test_assets", "sample_driver.png")
PORT = 8877; BASE = f"http://127.0.0.1:{PORT}/"
import datetime as _dt, zoneinfo as _zi
SUNDAY = _dt.datetime.now(_zi.ZoneInfo("Asia/Kolkata")).weekday() == 6
WB = json.load(open(WORKBOOK))
srv = subprocess.Popen([sys.executable, "-m", "http.server", str(PORT), "-d", OUT, "-b", "127.0.0.1"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(.8)
res = []; errs = []
import datetime as _dt
_sample = json.load(open(os.path.join(HERE, "sample_data.json")))   # the demo moves the sample so its "now" is today
_cut = (_dt.date.fromisoformat(_sample["now"][:10]) - _dt.timedelta(days=30)).isoformat()
STAFF_N = sum(1 for l in _sample["tables"]["loads"]
              if l["truck_stage"] == "under_loading" or (l["truck_stage"] in ("loaded", "in_transit", "delivered", "completed") and l["load_date"] >= _cut))
STAGES = {"planning": "5", "truck_fixed": "5", "under_loading": "11", "loaded": "5", "in_transit": "6", "delivered": "15", "completed": "5"}


def ok(name, fn):
    try:
        fn(); res.append(True); print("PASS", name, flush=True)
    except Exception as e:
        res.append(False); print("FAIL", name, " [", str(e).split("\n")[0][:250], "]", flush=True)


def truthy(v, msg=""):
    if not v: raise AssertionError(msg or repr(v))


def cdn(route):
    u = route.request.url
    route.fulfill(path=SBJS if "jsdelivr" in u else JSPDF if "jspdf.umd" in u else AUTOT if "autotable" in u else XLSX, content_type="text/javascript")


pw = sync_playwright().start()
br = pw.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
ctx = br.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, accept_downloads=True)
pg = ctx.new_page()
pg.route("https://cdn.jsdelivr.net/**", cdn); pg.route("https://cdnjs.cloudflare.com/**", cdn)
pg.route("https://fonts.googleapis.com/**", lambda r: r.fulfill(body="", content_type="text/css"))
pg.on("dialog", lambda d: d.accept())
pg.on("pageerror", lambda e: errs.append(str(e)))
pg.on("console", lambda m: errs.append(m.text) if m.type == "error" and "406" not in m.text and "Failed to load resource" not in m.text else None)


def shot(name, at=None, full=False):
    """Phone-screen picture. at = section to scroll to (its top goes just under the app bar)."""
    if at:
        loc = pg.locator(at).first
        loc.scroll_into_view_if_needed(); loc.evaluate("e => { e.scrollIntoView({block:'start'}); window.scrollBy(0, -(document.getElementById('top').offsetHeight + 8)); }")
    else: pg.evaluate("window.scrollTo(0, 0)")
    pg.evaluate("document.getElementById('toastHost').style.visibility = 'hidden'")
    if full: pg.evaluate("document.getElementById('nav').style.visibility = 'hidden'")   # a whole-page picture: the fixed menu bar would cover a row
    pg.wait_for_timeout(150)
    pg.screenshot(path=os.path.join(SHOTS, name + ".png"), full_page=full)
    pg.evaluate("document.getElementById('toastHost').style.visibility = ''; document.getElementById('nav').style.visibility = ''")


def as_person(login):
    pg.select_option("#demoWho", value=login)
    pg.wait_for_selector("#nav:not(.hidden)", timeout=10000)
    pg.wait_for_timeout(400)


def open_filter(key):
    for attempt in range(3):           # the list can re-render once while fresh data arrives
        pg.goto(BASE + "#/loads"); pg.wait_for_selector(".chip"); pg.wait_for_timeout(300)
        try: pg.click(f"[data-f={key}]", timeout=5000); break
        except Exception:
            print("  (filter retry)", key)
            if attempt == 2: shot("zz_filter_fail", False); print("FILTER FAIL", pg.url, pg.locator(".chip").all_inner_texts()); raise
    pg.wait_for_timeout(250)


def wait_load():
    pg.wait_for_selector("#pdfBtn", timeout=10000); pg.wait_for_timeout(250)


def sheet(values, ok_btn=True):
    sh = pg.wait_for_selector(".sheet")
    for k, v in values.items():
        el = pg.locator("#sf_" + k)
        t = el.evaluate("e => e.tagName + ':' + (e.type || '')")
        if t.startswith("SELECT"):
            el.select_option(value=str(v)[1:]) if str(v).startswith("=") else el.select_option(label=v)
        elif t.endswith("checkbox"): el.set_checked(bool(v))
        elif t.endswith("hidden"): pg.click(f".sheet [data-seg='{k}'][data-v='{v}']")   # Rajasthan / Others buttons
        elif t.endswith("file"): el.set_input_files(v)
        else: el.fill(str(v))
    if ok_btn:
        pg.click("#sheetOk")
        try: sh.wait_for_element_state("hidden", timeout=8000)
        except Exception:
            print("SHEET STUCK:", pg.locator(".sheet h2").all_inner_texts(), pg.locator("#sheetErr").all_inner_texts(), pg.locator(".toast").all_inner_texts()); raise


try:
    pg.goto(BASE); pg.wait_for_selector(".appchoices", timeout=15000); pg.wait_for_selector("[data-l]", timeout=5000)
    ok("demo opening page: Loads App and Mills App, the demo bar and one-tap logins", lambda: (expect(pg.locator("#demoBar")).to_be_visible(), expect(pg.locator("[data-pick]")).to_have_count(2), expect(pg.locator("[data-l]")).to_have_count(8)))
    shot("00_login")

    # ================================================= OWNER (one login for Aditya and Bharat)
    pg.click("[data-l='owner@adityatraders.demo']"); pg.wait_for_selector("#nav:not(.hidden)", timeout=10000); pg.wait_for_timeout(500)
    counts = {k: pg.locator(f".tile[data-goto={k}] .n").inner_text() for k in STAGES}
    ok("owner home: loads at every stage, no 'Going to load', 5 Completed", lambda: truthy(counts == STAGES, counts))
    ok("top bar: no '+ New load' and no refresh button", lambda: (expect(pg.locator("#topNew")).to_have_count(0), expect(pg.locator("#refreshBtn")).to_have_count(0)))
    ok("owner quick actions: New load, Add Truck, Expenses, Sawmill rates, Team", lambda: [expect(pg.locator(".qa a", has_text=t)).to_be_visible() for t in ["New load", "Add Truck", "Expenses", "Sawmill rates", "Team"]])
    ok("owner sees loads changed since last checked", lambda: expect(pg.locator(".banner.red")).to_contain_text("to check"))
    ok("money tiles show amounts (freight, collect, pay)", lambda: truthy(re.search(r"₹[\d,]+", pg.locator(".tile.money").first.inner_text())))
    ok("ready to bill = 5, payment pending = 5", lambda: (expect(pg.locator(".tile[data-goto=ready_to_bill] .n")).to_have_text("5"), expect(pg.locator(".tile[data-goto=payment_pending] .n")).to_have_text("5")))
    shot("01_owner_home")
    shot("02_owner_home_tiles", ".sect:has(h3:has-text('Loads by stage'))")

    for key in STAGES:
        open_filter(key); shot(f"10_list_{key}")
        (pg.locator(".loadc:not(:has-text('No sawmills yet'))").first if key == "under_loading" else pg.locator(".loadc").first).click(); wait_load()
        shot(f"11_load_{key}")
        if key == "under_loading": shot("11b_load_under_loading_mills", ".card:has(h3:has-text('Sawmills'))")
        if key == "in_transit": shot("11b_load_in_transit_slips", ".card:has(h3:has-text('Weigh slips'))")
        if key == "delivered": shot("11b_load_delivered_money", ".card:has(h3:has-text('Freight and expenses'))")
    for key in ["ready_to_bill", "billed", "payment_pending", "paid"]:
        open_filter(key); shot(f"12_list_{key}")
        ok(f"{key}: 5 loads", lambda: expect(pg.locator(".loadc")).to_have_count(5))
    open_filter("payment_pending"); pg.locator(".loadc").first.click(); pg.wait_for_selector("#editBill"); pg.wait_for_timeout(300); shot("13_load_payment_pending", ".card:has(h3:has-text('Billing'))")
    pg.goto(BASE + "#/expenses"); pg.wait_for_selector("#expMonth"); pg.wait_for_timeout(400); shot("14_expenses")
    ok("Expenses screen lists freight and other charges", lambda: (expect(pg.locator("main")).to_contain_text("Truck Freight"), truthy(re.search(r"₹[\d,]+", pg.locator("main").inner_text()))))
    pg.goto(BASE + "#/rates"); pg.wait_for_selector("#rMill"); pg.wait_for_timeout(400)
    pg.select_option("#rMill", label="Sri Lakshmi Saw Mill, Rajanagaram"); pg.wait_for_timeout(500); shot("15_rates")
    shot("15b_rates_history", ".card:has(h3:has-text('Rate history'))")
    ok("rate card keeps history (the 15 Nov large-size rise and the earlier rate)", lambda: truthy(pg.locator(".tl").count() >= 2, pg.locator(".tl").count()))
    tl = pg.evaluate("JSON.parse(localStorage.getItem('at3_demo_db_v319')).t.load_tallies.map(t => [t.load_id, t.allocation_id, t.id])")
    ok("sample data has piece tallies", lambda: truthy(len(tl) >= 10, len(tl)))
    pg.goto(BASE + f"#/load/{tl[0][0]}"); wait_load()
    ok("a sample load shows its piece tally and From-tally items", lambda: (expect(pg.locator(".tally").first).to_contain_text("CFT"), expect(pg.locator(".item .na-pill", has_text="From tally").first).to_be_visible()))
    shot("19_sample_tally_items", ".tally")
    pg.goto(BASE + f"#/tally/{tl[0][1]}/{tl[0][2]}"); pg.wait_for_selector("#tGrid")
    shot("19b_sample_tally_summary", "#tSum")
    pg.goto(BASE + "#/team"); pg.wait_for_selector("#addPerson"); shot("16_team")
    ok("Team: one owner login, accountant and 10 staff", lambda: (expect(pg.locator("main")).to_contain_text("Owner"), expect(pg.locator("main")).to_contain_text("Accountant"), expect(pg.locator("main")).to_contain_text("Gopi")))
    pg.goto(BASE + "#/parties"); pg.wait_for_selector(".loadc"); shot("17_parties_buyers")
    # 3.12: the owner searches a mill and opens its loads by date
    pg.goto(BASE + "#/mills"); pg.wait_for_selector("#millSearch"); pg.fill("#millSearch", "durga"); pg.wait_for_timeout(200)
    durga = pg.locator("main .line").filter(has=pg.locator("b", has_text=re.compile(r"^Durga Saw Mill$")))
    ok("3.12: owner's Mills: search finds Durga (and Kanaka Durga), with owner name and phone", lambda: truthy(pg.locator("main .line").count() == 2 and "Satyanarayana" in durga.inner_text() and "94400" in durga.inner_text()))
    shot("17c_owner_mills_search")
    durga.locator("a.btn", has_text="Loads by date").click(); pg.wait_for_selector("#mhFrom"); pg.wait_for_timeout(300)
    ok("3.12: a mill's loads by date: truck, wood, size, quantity and weigh slip", lambda: (expect(pg.locator(".loadc").first.locator(".veh")).to_be_visible(), expect(pg.locator(".loadc").first).to_contain_text("Weigh slip"), truthy(pg.locator(".loadc").count() >= 3)))
    shot("17b_mill_history")
    pg.goto(BASE + "#/updates"); pg.wait_for_selector(".tl"); shot("18_updates")
    ok("updates feed shows staff, accountant and owner entries", lambda: truthy(all(n in pg.locator("main").inner_text() for n in ["Accountant", "Owner"]) and re.search(r"Ravi|Suresh|Prasad|Naidu|Kiran|Srinu|Raju", pg.locator("main").inner_text())))
    ok("3.7: no update is headed 'Load #null'", lambda: expect(pg.locator(".tl", has_text="Load #null")).to_have_count(0))
    ok("3.10: every update on the Updates screen is labelled with a truck number and sawmill, or a sawmill's rates", lambda: truthy(all(re.match(r"([A-Z]{2}\d{2}[A-Z]{1,2}\d{3,4} · \S|L-\d{4} · truck not fixed yet|Sawmill rates · \S|Payment · \S)", x) for x in pg.locator("#upList .tl .where").all_inner_texts()), [x for x in pg.locator("#upList .tl .where").all_inner_texts() if not re.match(r"([A-Z]{2}\d{2}[A-Z]{1,2}\d{3,4} · \S|L-\d{4} · truck not fixed yet|Sawmill rates · \S|Payment · \S)", x)][:5]))
    total = pg.locator("#upList .tl").count()
    truck = re.search(r"([A-Z]{2}\d{2}[A-Z]{1,2}\d{3,4})", " ".join(pg.locator("#upList .tl .where").all_inner_texts())).group(1)
    spaced = truck[:2] + " " + truck[2:4] + " " + truck[4:]
    pg.fill("#upSearch", spaced.lower()); pg.wait_for_function("document.querySelector('#upInfo').textContent.includes('for')", timeout=8000); pg.wait_for_timeout(300)
    heads = pg.locator("#upList .tl .where").all_inner_texts()
    ok("3.7: search by truck number (typed with spaces) lists only that truck's updates", lambda: truthy(heads and all(truck in h for h in heads) and len(heads) < total, (truck, heads[:5], total)))
    shot("18b_updates_search_truck")
    pg.fill("#upSearch", "durga"); pg.wait_for_function("document.querySelector('#upInfo').textContent.includes('durga')", timeout=8000); pg.wait_for_timeout(300)
    rate_heads = [h for h in pg.locator("#upList .tl .where").all_inner_texts() if h.startswith("Sawmill rates")]
    ok("3.7: search by mill name shows that mill's rate cards (with the size) and no other mill's", lambda: truthy(rate_heads and all("Durga Saw Mill" in h for h in rate_heads) and pg.locator("#upList .tl", has_text="Sawmill rate set").filter(has_text="Large").count() > 0, rate_heads))
    ok("3.7: ...and updates from trucks that loaded at Durga", lambda: truthy(any(re.search(r"L-\d{4}", h) for h in pg.locator("#upList .tl .where").all_inner_texts())))
    shot("18c_updates_search_mill")
    pg.fill("#upSearch", "")

    # ================================================= STAFF Ravi: no planning, no money
    as_person("9848000001")
    shot("20_staff_home")
    ok("3.12: staff home: big Add Truck, then Under loading and Loaded only", lambda: (expect(pg.locator("main a.btn", has_text="+ Add Truck")).to_be_visible(), truthy(pg.locator("main .sect h3").all_inner_texts() == ["Under loading", "Loaded"], pg.locator("main .sect h3").all_inner_texts()), expect(pg.locator("#topNew")).to_have_count(0)))
    ok("3.12: staff home: no 'Loads by stage', no 'Pending documents', no money tiles, no quick actions", lambda: (expect(pg.locator(".tile")).to_have_count(0), expect(pg.locator(".banner.amber")).to_have_count(0), expect(pg.locator(".qa")).to_have_count(0)))
    ok("3.12: staff see trucks that have left as Loaded (purple), never In transit or Delivered", lambda: (expect(pg.locator(".pill.s-in_transit, .pill.s-delivered, .pill.s-completed")).to_have_count(0), truthy(pg.locator("main .loadc .pill.s-loaded").count() >= 1)))
    pg.goto(BASE + "#/loads"); pg.wait_for_selector(".chip")
    ok("3.12: staff filters are All, Under loading, Loaded", lambda: truthy(pg.locator(".chip").evaluate_all("els => els.map(e => e.firstChild.textContent)") == ["All", "Under loading", "Loaded"]))
    ok(f"3.12: staff list = trucks under loading + loaded in the last 30 days ({STAFF_N}); owner-only loads never reach staff", lambda: truthy(pg.locator(".loadc").count() == STAFF_N, pg.locator(".loadc").count()))
    pg.goto(BASE + "#/mills"); pg.wait_for_selector("#millSearch")
    ok("3.12: staff Mills page: name and village/area only (no owner, phone, Call, Add, Edit, Ask)", lambda: (expect(pg.locator("main")).to_contain_text("Durga Saw Mill"), expect(pg.locator("main")).not_to_contain_text("Satyanarayana"), expect(pg.locator("main")).not_to_contain_text("94400"),
        [expect(pg.locator(x)).to_have_count(0) for x in ["#addMill", "#askMills", "[data-editmill]", "a[href^='tel:']"]]))
    shot("20b_staff_mills")

    # register a truck: photo is compulsory, licence/C-Book optional
    pg.goto(BASE + "#/register"); pg.wait_for_selector("#lf")
    pg.fill("input[name=vehicle_no]", "ap 39 tb 5678"); pg.click("[data-seg=capacity_t] button[data-v='35']")
    ok("Add Truck form: no Capacity in CFT, no Transporter, no reason box", lambda: (expect(pg.locator("input[name=capacity_cft]")).to_have_count(0), expect(pg.locator("select[name=transporter_id]")).to_have_count(0), expect(pg.locator("[name=change_reason]")).to_have_count(0)))
    pg.fill("input[name=driver_name]", "Sankar"); pg.fill("input[name=driver_phone]", "9876543210")
    pg.click("#fSave"); pg.wait_for_timeout(600)
    ok("without the photo: red 'Driver photo with truck is mandatory.' and nothing saved", lambda: (expect(pg.locator("#regMust")).to_be_visible(), expect(pg.locator("#regMust")).to_contain_text("Driver photo with truck is mandatory."), truthy("#/register" in pg.url)))
    ok("licence and C-Book show 'Not Provided'", lambda: (expect(pg.locator("#reg-licence-st")).to_have_text("Not Provided"), expect(pg.locator("#reg-cbook-st")).to_have_text("Not Provided")))
    shot("21_register_missing_photo", "#regMust")
    ok("3.11: the driver photo offers Take photo and Upload", lambda: expect(pg.locator("#reg-driver label.btn")).to_have_text(["Take photo", "Upload"]))
    pg.set_input_files("#reg-driver-in", DRIVER); pg.wait_for_timeout(200)
    pg.click("#fSave"); wait_load()
    ok("truck saved straight at Under loading with the driver photo", lambda: (expect(pg.locator(".sect .pill.s-under_loading")).to_be_visible(), expect(pg.locator("#doc-driver .st")).not_to_have_text("Not Provided")))
    ok("staff see one big next-step button: Add sawmill", lambda: expect(pg.locator("#nextStep")).to_have_text("Add sawmill"))
    shot("21c_staff_next_step", ".card:has(h3:has-text('Truck stage'))")
    load_no = pg.locator("#title").inner_text().split(" ")[0]

    def add_alloc(name, typed=None):
        pg.click("#addAlloc"); pg.wait_for_selector("#sf_mill_name")
        if typed: pg.locator("#sf_mill_name").fill(typed); shot("21b_add_sawmill")
        sheet({"mill_name": name}); pg.wait_for_selector(f".alloc:has-text('{name}')", timeout=8000); pg.wait_for_timeout(300)

    def add_item(mill, vals):
        pg.locator(f".alloc:has-text('{mill}') [data-additem]").click(); sheet(vals); pg.wait_for_timeout(400); wait_load()
    add_alloc("Durga Saw Mill", "Durga"); add_alloc("Sai Ram Saw Mill")
    ok("3.12: saved party names reused; staff do not get the saved owner name", lambda: (expect(pg.locator(".alloc .sub")).to_have_count(0), expect(pg.locator("main")).not_to_contain_text("Chinna Rao")))
    add_item("Durga Saw Mill", {"wood_type": "Country Wood", "market": "rajasthan", "sizes_large": "700", "unit": "CFT"})
    add_item("Durga Saw Mill", {"wood_type": "Acacia", "market": "rajasthan", "sizes_medium": "200", "unit": "CFT"})
    pg.locator(".alloc:has-text('Sai Ram Saw Mill') [data-additem]").click(); pg.wait_for_selector("#sf_wood_type")
    vis = lambda: [t for t in pg.locator(".sheet .f:visible > span").all_inner_texts()]
    ok("3.13: Add wood item: wood type, item description, then Load for: Rajasthan or Others", lambda: (truthy(vis() == ["Wood type", "Item description", "Load for", "Unit"], vis()), truthy(pg.locator(".sheet [data-seg=market]").all_inner_texts() == ["Rajasthan", "Others"])))
    pg.locator("#sf_wood_type").fill("Country Wood"); pg.click(".sheet [data-seg=market][data-v=rajasthan]"); pg.wait_for_timeout(150)
    ok("3.13: Rajasthan shows Small, Medium and Large at once", lambda: (truthy(pg.locator(".sheet .sizes3 label > span").all_inner_texts() == ["Small", "Medium", "Large"]), truthy(all(pg.locator(x).is_visible() for x in ["#sf_sizes", "#sf_sizes_medium", "#sf_sizes_large"]))))
    pg.fill("#sf_sizes", "120"); pg.fill("#sf_sizes_medium", "80"); shot("22b_rajasthan_sizes")
    pg.click(".sheet [data-seg=market][data-v=others]"); pg.wait_for_timeout(150)
    ok("3.13: Others shows no sizes, just the quantity", lambda: truthy(vis() == ["Wood type", "Item description", "Load for", "Quantity", "Unit"], vis()))
    ok("units: CFT, CBM, RFT, SFT, Tons, Pieces (no Quintal or Kg)", lambda: truthy(pg.locator("#sf_unit option").all_inner_texts() == ["CFT", "CBM", "RFT", "SFT", "Tons", "Pieces"], pg.locator("#sf_unit option").all_inner_texts()))
    pg.locator("#sf_wood_type").fill("Teak"); pg.locator("#sf_quantity").fill("100"); pg.select_option("#sf_unit", label="Pieces")
    pg.locator("#sf_details").fill("6 ft × 5 in"); pg.locator(".drow .dp").nth(0).fill("60")
    pg.click("#sf_details_add"); pg.locator(".drow .dd").nth(1).fill("4 ft round"); pg.locator(".drow .dp").nth(1).fill("40")
    ok("3.8: '+ Add description' gives another description with its own pieces", lambda: truthy(pg.locator(".drow").count() == 2))
    shot("22a_add_wood_item")
    pg.click("#sheetOk"); pg.wait_for_selector(".sheet", state="detached", timeout=8000); wait_load()
    add_item("Sai Ram Saw Mill", {"wood_type": "Firewood", "market": "others", "details": "Round pieces", "quantity": "6", "unit": "Tons"})
    ok("3.8: the Teak item lists both descriptions with their pieces and the total", lambda: (expect(pg.locator(".item", has_text="Teak").locator(".dets")).to_contain_text("6 ft × 5 in · 60 pcs"), expect(pg.locator(".item", has_text="Teak").locator(".dets")).to_contain_text("Total in descriptions: 100 pcs")))
    ok("one truck, two sawmills, four wood items (one firewood with its shape)", lambda: (expect(pg.locator(".alloc")).to_have_count(2), expect(pg.locator(".item")).to_have_count(4), expect(pg.locator(".item", has_text="Firewood")).to_contain_text("Round pieces")))
    shot("22_staff_sawmills", ".card:has(h3:has-text('Sawmills'))")
    shot("22d_staff_save_load", "#saveLoad")
    ok("3.8: Save load, left of Share on WhatsApp, on one line", lambda: truthy(pg.locator("#saveLoad + a.wa").count() == 1 and abs(pg.locator("#saveLoad").bounding_box()["y"] - pg.locator("#saveLoad + a.wa").bounding_box()["y"]) < 2 and pg.locator("#saveLoad + a.wa").bounding_box()["height"] < 70, pg.locator("#saveLoad + a.wa").bounding_box()))
    ok("staff: no '+ Piece tally' (the office enters tallies)", lambda: expect(pg.locator("[data-newtally]")).to_have_count(0))
    staff_load = pg.url
    # piece tally at Durga, typed in the office by Lakshmi from the paper sheet: the workbook's sheet 1-1 (1 inch)
    as_person("accounts@adityatraders.demo"); pg.goto(staff_load); wait_load()
    pg.locator(".alloc:has-text('Durga Saw Mill') [data-newtally]").click(); pg.wait_for_selector("#tGrid")
    shot("27_tally_screen")
    pg.click('#tSz [data-sz="small"]'); pg.wait_for_timeout(150)
    ok("tally: Small shows only the Small lengths (1'6\" to 2'9\")", lambda: truthy(pg.locator("#tGrid tbody tr").count() == 6))
    shot("27b_tally_small_only")
    pg.click('#tSz [data-sz="all"]')
    for k, n in WB["sheets"]["1-1"]["counts"].items(): pg.locator(f'#tGrid input[data-k="{k}"]').fill(str(n))
    ok("tally: the workbook's sheet 1-1 gives 36.91 CFT and 477 pieces", lambda: (expect(pg.locator("#tTotal")).to_have_text("36.91"), expect(pg.locator('#tTh [data-th="1"] .c')).to_have_text("477")))
    pg.locator('#tGrid input[data-k="2.5|5"]').click()
    shot("28_tally_grid", ".tgrid")
    shot("29_tally_summary", "#tSum")
    pg.click("#tSave"); wait_load()
    ok("tally saved: Small / Medium / Large Mango items from tally", lambda: (expect(pg.locator(".alloc:has-text('Durga Saw Mill') .tally")).to_contain_text("36.91 CFT · 477 pcs"), expect(pg.locator(".alloc:has-text('Durga Saw Mill') .item .na-pill", has_text="From tally")).to_have_count(3)))
    shot("30_load_with_tally", ".alloc:has-text('Durga Saw Mill') .tally")
    as_person("9848000001"); pg.goto(staff_load); wait_load()

    ok("next step is loading done at the first sawmill", lambda: expect(pg.locator("#nextStep")).to_have_text("Loading done at Durga Saw Mill"))
    ok("two sawmills → two weigh-slip sections, 'Not Uploaded'", lambda: (expect(pg.locator(".slip")).to_have_count(2), expect(pg.locator(".slip .na-pill")).to_have_count(2)))

    def loading_done(mill):
        pg.click("#nextStep")      # the big button: "Loading done at <mill>"
        sheet({"slip": IMG})
        pg.wait_for_selector(f".alloc:has-text('{mill}') .ok-pill:has-text('Loading done')", timeout=10000); wait_load()
    loading_done("Durga Saw Mill")
    pg.click("#setStage"); sheet({"stage": "Loaded"}); pg.wait_for_timeout(400)
    ok("Loaded refused while Sai Ram has no weigh slip", lambda: expect(pg.locator(".toast")).to_contain_text("Upload the weigh slip for: Sai Ram Saw Mill"))
    loading_done("Sai Ram Saw Mill")
    shot("23_weigh_slips", ".card:has(h3:has-text('Weigh slips'))")
    ok("then the big button says Truck Loaded", lambda: expect(pg.locator("#nextStep")).to_have_text("Truck Loaded"))
    pg.click("#nextStep"); sheet({}); pg.wait_for_selector(".sect .pill.s-loaded", timeout=8000); wait_load()
    ok("3.12: staff mark the truck Loaded (no kata box) and stop there", lambda: (expect(pg.locator("main")).not_to_contain_text("Kata"), expect(pg.locator("#nextStep")).to_have_count(0), expect(pg.locator("main")).to_contain_text("Loading completed")))
    ok("staff see no updates or history: no Updates tab, no history list", lambda: (expect(pg.locator("#navUpdates")).to_be_hidden(), expect(pg.locator("h3", has_text="Updates and history")).to_have_count(0), expect(pg.locator(".tl")).to_have_count(0)))
    pg.fill("#noteText", "Tarpaulin tied, leaving at 6 pm"); pg.click("#noteForm button"); pg.wait_for_selector("text=Update sent to the office")
    shot("24_staff_after_loading")
    ok("loading document preview: each sawmill with its wood Small → Medium → Large", lambda: (expect(pg.locator("#docPreview img")).to_have_count(1), truthy([c.split("\n")[0] for c in pg.locator("#docPreview tbody td:nth-child(2)").all_inner_texts()][:1] == ["Durga Saw Mill"]), truthy(pg.locator("#docPreview").inner_text().find("Small") < pg.locator("#docPreview").inner_text().find("Large"))))
    shot("25_staff_pdf_button", ".card:has(h3:has-text('Loading document'))")
    shot("26_staff_send_update", ".card:has(h3:has-text('Send an update'))")
    body = pg.locator("main").inner_text()
    ok("staff load page shows no ₹, rates, freight or expenses", lambda: truthy(not [w for w in ["₹", "Purchase", "Freight", "expense", "Billing", "Payments"] if w in body], [w for w in ["₹", "Purchase", "Freight", "expense", "Billing", "Payments"] if w in body]))

    with pg.expect_download(timeout=20000) as dl:
        pg.click("#pdfBtn")
    pdf = os.path.join(SHOTS, "staff_loading_details.pdf"); dl.value.save_as(pdf)
    text = "\n".join(p.extract_text() for p in PdfReader(pdf).pages)
    pos = [text.find(h) for h in ["Sl. No.", "Saw Mill Name", "Name of Product", "Size", "Quantity", "Unit"]]
    ok("PDF: TRUCK LOADING / DISPATCH DETAILS, Sl. No. then Saw Mill Name", lambda: truthy("TRUCK LOADING / DISPATCH DETAILS" in text and all(p >= 0 for p in pos) and pos == sorted(pos), pos))
    ok("PDF rows carry sawmill, wood, size, quantity, unit", lambda: truthy(all(t in text for t in ["Durga Saw Mill", "Sai Ram Saw Mill", "Country Wood", "Acacia", "Teak", "Large", "700", "Pieces", "Firewood - Round pieces", "AP39TB5678", "Sankar"]), text[:300]))
    ok("PDF: Durga's tally items by size, Small first (20.36 before 700)", lambda: truthy("Mango" in text and 0 <= text.find("20.36") < text.find("700"), text[:600]))
    draws = sum(pg_.get_contents().get_data().count(b" Do") for pg_ in PdfReader(pdf).pages)
    ok("3.12: PDF ends with Prepared by, then the driver photo and each weigh slip (the logo, then 3 photos)", lambda: truthy(draws == 4 and 0 <= text.find("Prepared by") < text.find("Driver with truck") < text.find("Weigh slip - Durga Saw Mill") < text.find("Weigh slip - Sai Ram Saw Mill"), (draws, text[-400:])))
    gone = [w for w in ["Kata", "Destination", "Consign", "Dispatch From", "Driver acknowledgement", "Loading confirmation"] if w in text]
    ok("3.12: PDF has no consignor/consignee, kata, destination or acknowledgement boxes", lambda: truthy(not gone, gone))
    ok("3.8: the only piece counts in the PDF are the item descriptions' (no tally counts)", lambda: truthy("6 ft x 5 in - 60 pcs" in text and "4 ft round - 40 pcs" in text and text.count(" pcs") == 2, text[:1500]))
    bad = [w for w in ["Rate", "Amount", "GST", "Taxable", "Total", "Balance", "Freight", "Bank", "Payment", "₹", "Rs."] if w in text]
    ok("PDF has no financial values or fields", lambda: truthy(not bad, bad))

    leak = pg.evaluate("""async () => {
      const sb = window.supabase.createClient(window.ADITYA_CONFIG.url, 'x', {global:{fetch: window.ADITYA_CONFIG.fetch}, auth:{storageKey:'probe'}});
      await sb.auth.signInWithPassword({email:'9848000001@staff.adityatraders.in', password: window.ADITYA_DEMO.password});
      const out = {};
      for (const t of ['load_costs','line_prices','load_billing','payments','sawmill_rates','v_balances','expense_categories','sawmill_contacts','parties']) { const r = await sb.from(t).select('*'); out[t] = (r.data||[]).length; }
      const va = await sb.from('v_allocations').select('sawmill_phone'); out.alloc_phones = (va.data||[]).filter(x => x.sawmill_phone).length;
      const vb = await sb.from('v_loads').select('party_name,party_phone'); out.buyers = (vb.data||[]).filter(x => x.party_name || x.party_phone).length;
      const st = await sb.from('loads').update({truck_stage: 'in_transit'}).eq('truck_stage', 'loaded').select('id'); out.moved_past_loaded = st.error ? 0 : (st.data||[]).length;
      const v = await sb.from('v_loads').select('freight_total,costs_total,purchase_total,invoice_total,bill_stage'); out.v_loads_money = (v.data||[]).filter(x => Object.values(x).some(y => y !== null)).length;
      const r = await sb.from('v_lines').select('rate,amount'); out.line_money = (r.data||[]).filter(x => x.rate !== null || x.amount !== null).length;
      const a = await sb.from('activity').select('visibility,truck_stage'); out.history_rows = (a.data||[]).length; out.money_or_planning_history = (a.data||[]).filter(x => x.visibility !== 'all' || ['planning','truck_fixed'].includes(x.truck_stage)).length;
      const pl = await sb.from('loads').select('id').in('truck_stage', ['planning','truck_fixed']); out.planning_loads = (pl.data||[]).length;
      const w = await sb.from('load_costs').insert({load_id: 1, cost_type: 'Fuel', amount: 1}); out.expense_insert_ok = w.error ? 0 : 1;
      try { await window.ADITYA_CONFIG.fileUrl('expenses/1/x.jpg'); out.receipt_link = 1; } catch (e) { out.receipt_link = 0; }
      return out; }""")
    ok("demo keeps the staff rules: no expenses, rates, bills, payments, balances, history, planning loads, mill contacts or buyers; cannot move past Loaded", lambda: truthy(all(v == 0 for v in leak.values()), leak))

    # ================================================= ACCOUNTANT: sees changes, bills; views but cannot enter rates/charges
    as_person("accounts@adityatraders.demo")
    pg.goto(BASE + "#/loads"); pg.wait_for_selector(".loadc")
    pg.locator(".loadc", has_text="AP39TB5678").first.click(); wait_load()
    ok("accountant: Ravi's truck flagged by his update; history shows Ravi and the exact time", lambda: (expect(pg.locator(".banner.red, .banner.blue").first).to_be_visible(), expect(pg.locator(".tl", has_text="Tarpaulin tied").first).to_contain_text("Ravi")))
    ok("3.6: the history lists only rates, freight, bills, payments and updates (no trucks, sawmills, wood items or weigh slips)", lambda: [expect(pg.locator(".tl", has_text=t)).to_have_count(0) for t in ["Truck at sawmill", "wood item", "Uploaded document", "Added load", "Loading done"]])
    ok("accountant cannot enter charges or rates (owner login only)", lambda: (expect(pg.locator("#addExp")).to_have_count(0), expect(pg.locator("[data-rate]")).to_have_count(0)))
    shot("30_accountant_sees_staff_change")
    pg.click("#chk"); pg.wait_for_selector("text=Marked as checked"); pg.wait_for_timeout(300)
    open_filter("ready_to_bill"); pg.locator(".loadc").first.click(); pg.wait_for_selector("#editBill")
    pg.click("#editBill"); sheet({"invoice_no": "AT/26-27/999", "sale_rate": "435", "gst_mode": "none"})
    pg.wait_for_selector(".sect .pill.b-billed")
    ok("accountant bills a delivered load → Billed", lambda: expect(pg.locator(".sect .pill.b-billed")).to_be_visible())
    pg.click("#addPay"); sheet({"amount": "1000", "reference": "UTR-DEMO"}); pg.wait_for_selector(".sect .pill.b-payment_pending")
    ok("part payment → Payment pending", lambda: expect(pg.locator(".sect .pill.b-payment_pending")).to_be_visible())
    shot("31_accountant_billing", ".card:has(h3:has-text('Billing'))")

    # ================================================= OWNER enters freight, a charge and a rate on Ravi's truck
    as_person("owner@adityatraders.demo")
    pg.goto(BASE + "#/loads"); pg.wait_for_selector(".loadc")
    pg.locator(".loadc", has_text="AP39TB5678").first.click(); wait_load()
    pg.click("#addExp"); sheet({"cost_type": "Truck Freight", "amount": "95000"}); wait_load()
    pg.click("#addExp"); sheet({"cost_type": "Hamali / Loading", "amount": "6000", "allocation_id": "Durga Saw Mill", "receipt": IMG})
    pg.wait_for_selector(".tot:has-text('Hamali / Loading')", timeout=10000); wait_load()
    pg.locator(".alloc:has-text('Durga Saw Mill') .item:has-text('Country Wood'):has-text('Large') [data-rate]").click()
    sheet({"rate": "350"}); wait_load()
    ok("owner: freight + hamali recorded; 700 × ₹350 = ₹2,45,000 on the item", lambda: (expect(pg.locator(".tot", has_text="Truck Freight")).to_be_visible(), expect(pg.locator(".item:has-text('Country Wood'):has-text('Large') .price")).to_contain_text("₹2,45,000")))
    shot("40_owner_money_on_truck", ".card:has(h3:has-text('Freight and expenses'))")
    shot("40b_owner_rate_on_item", ".card:has(h3:has-text('Sawmills'))")
    as_person("accounts@adityatraders.demo")
    pg.goto(BASE + "#/loads"); pg.wait_for_selector(".loadc")
    ok("accountant's list shows Ravi's truck as Changed after the owner's entries", lambda: expect(pg.locator(".loadc.edited", has_text="AP39TB5678")).to_be_visible())
    pg.locator(".loadc", has_text="AP39TB5678").first.click(); wait_load()
    ok("accountant sees the owner's freight, charge and rate in red, with who and when", lambda: (expect(pg.locator(".banner.red")).to_contain_text("since you checked"), expect(pg.locator(".tl.new", has_text="Truck Freight").first).to_be_visible(), truthy(pg.locator(".tl.new").count() >= 3, pg.locator(".tl.new").count())))
    ok("accountant views the owner's rate and freight on the truck", lambda: (expect(pg.locator(".item:has-text('Country Wood'):has-text('Large') .price")).to_contain_text("₹2,45,000"), expect(pg.locator(".tot", has_text="Truck Freight")).to_be_visible()))
    shot("42_accountant_red_flags")
    shot("42b_accountant_red_history", ".card:has(h3:has-text('Updates and history'))")
    as_person("owner@adityatraders.demo")
    pg.goto(BASE + "#/updates"); pg.wait_for_selector(".tl")
    ok("owner's Updates shows Ravi's note and the accountant's bill", lambda: truthy("Tarpaulin tied" in pg.locator("main").inner_text() and "Accountant" in pg.locator("main").inner_text()))
    shot("41_owner_updates_after")
    # 3.9: the update search on Home and in each load's history
    pg.goto(BASE + "#/"); pg.wait_for_selector("#homeSearch")
    pg.goto(BASE + "#/loads"); pg.wait_for_selector(".loadc"); pg.locator(".loadc", has_text="AP39TB5678").first.click(); wait_load()
    ok("3.9: a load's Updates and history has the search box", lambda: expect(pg.locator("#histCard #loadSearch input")).to_be_visible())
    shot("41b_history_search", "#histCard")
    pg.fill("#loadSearch input", "durga"); pg.click("#loadSearch button"); pg.wait_for_url("**#/updates", timeout=8000)
    pg.wait_for_function("document.querySelector('#upInfo') && document.querySelector('#upInfo').textContent.includes('durga')", timeout=8000)
    ok("3.9: ...it opens Updates with the mill's results", lambda: expect(pg.locator("#upList .tl", has_text="Durga Saw Mill").first).to_be_visible())
    pg.fill("#upSearch", ""); pg.wait_for_timeout(400)

    # ================================================= OWNER completes Ravi's truck with one note
    pg.goto(BASE + "#/loads"); pg.wait_for_selector(".loadc")
    pg.locator(".loadc", has_text="AP39TB5678").first.click(); wait_load()
    with pg.expect_download(timeout=20000) as dl3:
        pg.click("#ownerPdfBtn")
    otext = "\n".join(p.extract_text() for p in PdfReader(dl3.value.path()).pages)
    ok("owner copy PDF: same table plus Rate and Amount (700 × Rs. 350 = Rs. 2,45,000)", lambda: truthy("OWNER COPY" in otext and "Rate" in otext and "Amount" in otext and "Rs. 2,45,000" in otext, otext[:800]))
    pg.click("#nextStage"); sheet({}); pg.wait_for_selector(".sect .pill.s-in_transit", timeout=8000); wait_load()
    # 3.8: dispatched → the owner uploads the final weigh slip and exports the load
    ok("3.8: once dispatched, the owner gets 'Final weigh slip and export'", lambda: (expect(pg.locator("#endCard")).to_be_visible(), expect(pg.locator("#endCard .na-pill")).to_have_text("Not Uploaded")))
    pg.set_input_files("#finalPick", IMG); pg.wait_for_selector("#endCard .ok-pill", timeout=10000); wait_load()
    shot("46_final_slip_export", "#endCard")
    with pg.expect_download(timeout=30000) as dl6:
        pg.click("#endPdf")
    dl6.value.save_as(os.path.join(SHOTS, "owner_end_export.pdf")); ep = PdfReader(os.path.join(SHOTS, "owner_end_export.pdf"))
    ok("3.8: Export PDF: the owner copy with the final weigh slip on the last page", lambda: truthy("OWNER COPY" in ep.pages[0].extract_text() and "Final weigh slip" in ep.pages[-1].extract_text() and ep.pages[-1].get_contents().get_data().count(b' Do') == 1, (len(ep.pages), ep.pages[-1].extract_text()[:300], len(ep.pages[-1].images))))
    with pg.expect_download(timeout=30000) as dl7:
        pg.click("#endXlsx")
    ok("3.8: Export Excel downloads this load's workbook", lambda: truthy(dl7.value.suggested_filename.startswith("L-") and dl7.value.suggested_filename.endswith(".xlsx"), dl7.value.suggested_filename))
    shot("47_owner_bottom_buttons", "#saveLoad")
    ok("3.8: owner's buttons fit the phone: Save load and Share on WhatsApp on one line, Delete load below", lambda: truthy(abs(pg.locator("#saveLoad").bounding_box()["y"] - pg.locator("#saveLoad + a.wa").bounding_box()["y"]) < 2 and pg.locator("#delLoad").bounding_box()["y"] > pg.locator("#saveLoad").bounding_box()["y"] + 20 and pg.locator("#saveLoad + a.wa").bounding_box()["height"] < 70))
    pg.click("#nextStage"); sheet({}); pg.wait_for_selector(".sect .pill.s-delivered", timeout=8000); wait_load()
    ok("the owner's last step is Complete (approve)", lambda: expect(pg.locator("#nextStage")).to_have_text("Complete (approve)"))
    pg.click("#nextStage"); sheet({"change_reason": "Approved by Aditya, all pieces received"}); pg.wait_for_selector(".sect .pill.s-completed", timeout=8000); wait_load()
    ok("completed truck shows who completed it, when, and the note", lambda: (expect(pg.locator("#doneNote")).to_contain_text("Completed by"), expect(pg.locator("#doneNote")).to_contain_text("Approved by Aditya")))
    shot("45_completed_note", ".card:has(h3:has-text('Truck stage'))")

    # ================================================= 3.15: attendance and daily updates
    RAVI = pg.evaluate("JSON.parse(localStorage.getItem('at3_demo_db_v319')).t.profiles.find(p => p.full_name === 'Ravi').id")
    TODAY = pg.evaluate("new Date().toLocaleDateString('en-CA', {timeZone: 'Asia/Kolkata'})")
    as_person("9848000001"); pg.goto(BASE + "#/"); pg.wait_for_selector("#attCard .banner", timeout=8000)
    ok("3.15: staff home asks Ravi for today's attendance (not marked yet), Add Truck still first", lambda: (expect(pg.locator("#attCard")).to_contain_text("Attendance not marked yet"), expect(pg.locator("main a.btn", has_text="+ Add Truck")).to_be_visible()))
    shot("60_staff_home_attendance")
    pg.click("#navDay"); pg.wait_for_selector("[data-mark=present]")
    ok("3.15: My day: Present / Half day / Absent, this week's target from the owner, earlier days already marked", lambda: (truthy(pg.locator("[data-mark]").all_inner_texts() == ["Present", "Half day", "Absent"]),
        expect(pg.locator("main")).to_contain_text("Load 3 trucks from the Peddapuram mills"), truthy(pg.locator(".wk .am-present, .wk .am-half, .wk .am-absent").count() >= (0 if SUNDAY else 1))))   # on a Sunday the week has no earlier day
    pg.click("[data-mark=present]"); pg.wait_for_selector("[data-mark=present][aria-pressed=true]", timeout=8000)
    pg.click("#addVisit"); sheet({"place": "durga saw mill", "work": "Checked 300 CFT teak; loading tomorrow"}); pg.wait_for_selector("text=Checked 300 CFT teak", timeout=8000)
    pg.fill("#dayNote", "Truck for Durga fixed for tomorrow"); pg.click("#saveNote"); pg.wait_for_timeout(700)
    vis = pg.evaluate("(id) => JSON.parse(localStorage.getItem('at3_demo_db_v319')).t.day_visits.filter(v => v.person_id === id && v.work.startsWith('Checked 300')).map(v => [v.place, v.sawmill_id !== null])", RAVI)
    ok("3.15: the place is saved under the saved mill's name (typed in small letters), with the day-end note", lambda: (truthy(vis == [["Durga Saw Mill", True]], vis), expect(pg.locator(f".wkd[data-day='{TODAY}'] .am.am-present")).to_have_text("P")))
    shot("61_staff_my_day", full=True)
    past = pg.evaluate("""async (id) => { const y = new Date(Date.now() - 864e5).toLocaleDateString('en-CA', {timeZone: 'Asia/Kolkata'});
        const C = window.ADITYA_CONFIG, c = window.supabase.createClient(C.url, C.key, {auth: {storageKey: 'probe315', persistSession: false}, global: {fetch: C.fetch}});
        await c.auth.signInWithPassword({email: '9848000001@staff.adityatraders.in', password: window.ADITYA_DEMO.password});
        const r = await c.from('attendance').insert({person_id: id, day: y, mark: 'present'}); return r.error ? r.error.message : 'saved'; }""", RAVI)
    ok("3.15: staff cannot fill an earlier day (the owner corrects those)", lambda: truthy("only fill in today" in past, past))
    pg.goto(BASE + "#/attendance"); pg.wait_for_timeout(600)
    ok("3.15: staff are sent to My day if they open everyone's attendance", lambda: truthy(pg.url.endswith("#/day"), pg.url))

    as_person("owner@adityatraders.demo"); pg.goto(BASE + "#/"); pg.wait_for_selector("#attCard .banner", timeout=8000)
    ok("3.15: owner home: today's attendance with 1 not marked (Gopi)", lambda: (expect(pg.locator("#attCard")).to_contain_text("Attendance today"), expect(pg.locator("#attCard")).to_contain_text("1 not marked")))
    ok("3.15.1: the owner has 'Attendance' in the menu bar (staff have 'My day')", lambda: (expect(pg.locator("#navDay")).to_have_text("Attendance"), truthy(pg.locator("#navDay").get_attribute("href") == "#/attendance")))
    pg.click("#attCard a"); pg.wait_for_selector("table.attg")
    ok("3.15: the owner's week: everyone except the owner (11), Ravi P today with his place", lambda: (truthy(pg.locator("table.attg tbody tr").count() == 11, pg.locator("table.attg tbody tr").count()),
        expect(pg.locator(f"[data-cell='{RAVI}|{TODAY}']")).to_have_text("P"), expect(pg.locator(".att-today")).to_contain_text("Not marked")))
    shot("62_owner_attendance_week", full=True)
    pg.locator(f"[data-cell='{RAVI}|{TODAY}']").click(); pg.wait_for_selector(".sheet")
    ok("3.15: tapping Ravi's day shows his place and day-end note", lambda: (expect(pg.locator(".sheet")).to_contain_text("Durga Saw Mill"), expect(pg.locator(".sheet")).to_contain_text("Truck for Durga fixed for tomorrow")))
    pg.click("#sheetOk"); pg.wait_for_selector("[data-seg=mark]")
    pg.check("#sf_overtime"); pg.fill("#sf_note", "Stayed for night loading"); pg.click("#sheetOk"); pg.wait_for_timeout(900)
    ok("3.15: the owner adds overtime to Ravi's day: OT on the cell", lambda: expect(pg.locator(f"[data-cell='{RAVI}|{TODAY}'] sup.ot")).to_have_text("OT"))
    for _ in range(3):
        if pg.locator("table.attg .am-holiday").count(): break
        pg.click("#awPrev"); pg.wait_for_selector("table.attg"); pg.wait_for_timeout(300)
    ok("3.15: earlier weeks: the owner's holiday (H) and owner-marked overtime show in the grid", lambda: truthy(pg.locator("table.attg .am-holiday").count() >= 11 and pg.evaluate("JSON.parse(localStorage.getItem('at3_demo_db_v319')).t.attendance.filter(a => a.overtime).length") >= 5, pg.locator("table.attg .am-holiday").count()))
    shot("63_owner_attendance_holiday", full=True)
    pg.click("#awNow"); pg.wait_for_selector("#awNow", state="detached")
    pg.locator(f"table.attg a[href='#/attendance/{RAVI}']").click(); pg.wait_for_selector("#editTarget")
    ok("3.15: Ravi's week: the owner's target and the change history (who and when)", lambda: (expect(pg.locator("main")).to_contain_text("Load 3 trucks from the Peddapuram mills"),
        expect(pg.locator(".card", has_text="Changes this week")).to_contain_text("overtime"), expect(pg.locator(".card", has_text="Changes this week")).to_contain_text("Owner")))
    shot("64_owner_person_week", full=True)

    as_person("accounts@adityatraders.demo"); pg.goto(BASE + "#/day"); pg.wait_for_selector("[data-mark]")
    ok("3.15: the accountant marks their own day too and sees nobody else's", lambda: (expect(pg.locator("#navDay")).to_be_visible(), truthy(pg.locator("table.attg").count() == 0), expect(pg.locator("main")).not_to_contain_text("Ravi")))

    # ================================================= 3.16 / 3.18: the Mills App
    DBK = "JSON.parse(localStorage.getItem('at3_demo_db_v319')).t"
    as_person("owner@adityatraders.demo"); pg.goto(BASE + "#/"); pg.wait_for_selector(".appsw")
    pg.click("[data-app=mill]"); pg.wait_for_selector(".millcard")
    ok("3.18: the owner's Mills App: Sabbavaram and Ramachandrapuram (+ Add New Mill), the van and two lorries, this week's spending", lambda: (truthy(pg.locator(".millcard").count() == 2, pg.locator(".millcard").count()),
        expect(pg.locator(".millcard", has_text="Sabbavaram Mill")).to_contain_text("Week's pay"), expect(pg.locator(".millcard", has_text="Sabbavaram Mill")).to_contain_text("This week"), expect(pg.locator("[data-addmill]")).to_be_visible(),
        expect(pg.locator("main")).to_contain_text("AP05TJ4321"), expect(pg.locator("main")).to_contain_text("Under repair"), expect(pg.locator(".tile.money").first).to_contain_text("₹"),
        truthy(pg.locator("#nav a:visible").all_inner_texts() == ["Home", "Today", "Week", "Vehicles", "Expenses", "More"], pg.locator("#nav a:visible").all_inner_texts())))
    shot("65_owner_mill_home", full=True)
    pg.locator(".millcard", has_text="Sabbavaram Mill").click(); pg.wait_for_selector(".mcal")
    shot("65b_mill_month", full=True)
    cnt = lambda: {k: pg.locator(".mcal .mc-" + k).count() for k in ("done", "hol", "part")}
    m1 = cnt(); pg.click("#moPrev"); pg.wait_for_timeout(700); m0 = cnt(); pg.click("#moNext"); pg.wait_for_timeout(700)
    ok("3.18: a mill's month (this and last): saved days, holidays, a started day not saved", lambda: truthy(m1["done"] + m0["done"] >= 8 and m1["hol"] + m0["hol"] >= 1 and m1["part"] + m0["part"] >= 1, (m0, m1)))
    pg.click(".bigday"); pg.wait_for_selector(".steps")
    ok("3.18: today's book: five steps, attendance first", lambda: (expect(pg.locator(".step")).to_have_count(5), expect(pg.locator(".step.on")).to_contain_text("Attendance")))
    shot("65c_day_book", full=True)
    UNIT = pg.evaluate(f"{DBK}.mill_units.find(u => u.name === 'Sabbavaram Mill').id")
    pg.goto(BASE + f"#/m/u/{UNIT}/week"); pg.wait_for_selector("#mwPdf")
    ok("3.19: the week like the register: groups with subtotals, NMR row, weekly abstract, PDF, WhatsApp and Excel", lambda: (truthy(pg.locator("table.attg tbody tr").count() >= 8), expect(pg.locator("tr.sub", has_text="Saw subtotal")).to_be_visible(),
        expect(pg.locator(".abs")).to_contain_text("Weekly abstract"), expect(pg.locator(".abs")).to_contain_text("Tea"), expect(pg.locator(".tile.money")).to_contain_text("₹")))
    shot("66_mill_week_pay", full=True)
    pg.goto(BASE + f"#/m/u/{UNIT}/pl"); pg.wait_for_selector("#plPdf"); pg.click("#plPrev"); pg.wait_for_timeout(700); pg.wait_for_selector("#plPdf")
    ok("3.19: the owner's profit or loss for last week: result, Why, sorted costs, sales, stock", lambda: (expect(pg.locator(".plres")).to_contain_text("₹"), expect(pg.locator("ul.why").first).to_contain_text("Biggest costs"),
        truthy(pg.locator("details.plsec").count() >= 4, pg.locator("details.plsec").count()), expect(pg.locator(".card", has_text="Money in")).to_contain_text("@ ₹1,100")))
    ok("3.19: last week: profit after stock (the owner's stock values)", lambda: expect(pg.locator(".card", has_text="Stock in the yard")).to_contain_text("Profit after stock"))
    shot("66c_mill_profit_loss", full=True)
    pg.click("[data-plk='month']"); pg.wait_for_timeout(700); pg.wait_for_selector("#plPdf")
    shot("66d_mill_profit_month", full=True)
    pg.goto(BASE + f"#/m/u/{UNIT}/sup"); pg.wait_for_selector("#addSup")
    ok("3.18: wood suppliers with what we gave and what we got", lambda: truthy(pg.locator(".loadc").count() == 3))
    shot("66b_suppliers", full=True)
    pg.goto(BASE + "#/m/sum"); pg.wait_for_selector("#sumXlsx"); pg.click("[data-per=month]"); pg.wait_for_selector("[data-per=month][aria-pressed=true]"); pg.wait_for_selector("#sumXlsx")
    if pg.locator(".card", has_text="Money spent").inner_text().count("Total") == 0: pg.click("#pPrev") if pg.locator("#pPrev").count() else None; pg.wait_for_timeout(600)
    ok("3.16: the Mill summary: money by kind and by vehicle, and the workers' week", lambda: (expect(pg.locator(".card", has_text="Money spent")).to_contain_text("Total"), expect(pg.locator(".card", has_text="Vehicles")).to_contain_text("AP05TJ4321"),
        expect(pg.locator(".card", has_text="Mill workers")).to_contain_text("Ramu")))
    shot("67_owner_mill_summary", full=True)
    pg.goto(BASE + "#/updates"); pg.wait_for_selector("#attSum .card")
    ok("3.16: the owner's Updates start with the week's attendance: only leaves, half days and OT", lambda: (expect(pg.locator("#attSum")).to_contain_text("Only leaves (A), half days (½) and overtime (OT)"), expect(pg.locator("#navLoads")).to_be_visible()))
    shot("68_owner_updates_attendance", full=False)

    as_person("9848000011"); pg.wait_for_selector(".mcal")
    ok("3.18: Kittu (Sabbavaram) opens straight on his mill's month: no Loads, no switch", lambda: (truthy(pg.url.endswith(f"#/m/u/{UNIT}"), pg.url), expect(pg.locator(".appsw")).to_have_count(0),
        truthy(pg.locator("#nav a:visible").all_inner_texts() == ["Home", "Today", "Week", "Suppliers", "More"], pg.locator("#nav a:visible").all_inner_texts())))
    pg.click(".bigday"); pg.wait_for_selector(".steps")
    NAG = pg.evaluate(f"{DBK}.mill_workers.find(w => w.name === 'Nagesh').id")
    pg.click(f"[data-wm='{NAG}|present']"); pg.wait_for_selector(f"[data-wm='{NAG}|present'][aria-pressed=true]", timeout=8000)
    ok("3.16: one tap marks Nagesh present for today", lambda: truthy(pg.evaluate(f"(id) => {DBK}.mill_attendance.filter(a => a.worker_id === id && a.mark === 'present').length", NAG) >= 1))
    pg.click(".step[data-step='cash']"); pg.wait_for_selector("#cashOut"); pg.click("#cashOut"); sheet({"category": "Expense", "item": "Rope", "qty": "1", "amount": "100"}); pg.wait_for_timeout(400)
    ok("3.19: Kittu adds today's rope in the cash book (item, quantity, amount)", lambda: truthy(pg.evaluate(f"{DBK}.mill_cash.filter(x => x.item === 'Rope' && Number(x.qty) === 1 && x.amount === 100).length") >= 1))
    pg.goto(BASE + f"#/m/u/{UNIT}"); pg.wait_for_selector(".mcal")
    ok("3.19: Kittu's mill page lists the days not saved yet", lambda: expect(pg.locator(".banner.amber").first).to_contain_text("Not saved yet"))
    shot("69b_supervisor_not_saved", full=False)
    pg.locator(".banner.amber a.btn").first.click(); pg.wait_for_selector(".steps")
    ok("3.19: an earlier day that is not saved opens for filling", lambda: (expect(pg.locator(".banner.amber").first).to_contain_text("Filling an earlier day"), expect(pg.locator("#daySave")).to_be_visible()))
    shot("69c_supervisor_earlier_day", full=True)
    other = pg.evaluate(f"{DBK}.mill_units.find(u => u.name === 'Ramachandrapuram Mill').id")
    pg.goto(BASE + f"#/m/u/{other}"); pg.wait_for_timeout(800)
    ok("3.18: Kittu cannot open Ramachandrapuram's book", lambda: truthy(pg.url.endswith(f"#/m/u/{UNIT}"), pg.url))
    shot("69_supervisor_day_book", full=True)

    as_person("9848000012"); pg.wait_for_selector(".mcal")
    VANID = pg.evaluate(f"{DBK}.vehicles.find(v => v.vehicle_no === 'AP05TJ4321').id")
    pg.goto(BASE + f"#/m/veh/{VANID}"); pg.wait_for_selector("#vTrip")
    pg.click("#vTrip"); sheet({"to_place": "Kakinada", "purpose": "Planks to a buyer"}); pg.wait_for_timeout(500)
    pg.click("#vMoney"); sheet({"amount": "400"}); pg.wait_for_timeout(500)
    ok("3.16: Babu (the van) adds a trip and money given to the driver; he has no attendance", lambda: (expect(pg.locator("#navMAtt")).to_be_hidden(),
        truthy(pg.evaluate(f"{DBK}.vehicle_runs.some(r => r.to_place === 'Kakinada' && r.purpose === 'Planks to a buyer')") and pg.evaluate(f"{DBK}.mill_expenses.some(x => x.kind === 'driver' && x.amount === 400)"))))
    shot("70_van_week", full=True)
    past = pg.evaluate("""async (vid) => { const y = new Date(Date.now() - 864e5).toLocaleDateString('en-CA', {timeZone: 'Asia/Kolkata'});
        const C = window.ADITYA_CONFIG, c = window.supabase.createClient(C.url, C.key, {auth: {storageKey: 'probe316', persistSession: false}, global: {fetch: C.fetch}});
        await c.auth.signInWithPassword({email: '9848000012@staff.adityatraders.in', password: window.ADITYA_DEMO.password});
        const r = await c.from('vehicle_runs').insert({vehicle_id: vid, day: y, to_place: 'X'}); return r.error ? r.error.message : 'saved'; }""", VANID)
    ok("3.16: an earlier day's trip is refused for Babu (the owner corrects those)", lambda: truthy("only fill in today" in past, past))

    as_person("9848000001"); pg.goto(BASE + "#/"); pg.wait_for_selector("main a.btn")
    ok("3.16: loads staff without Mill permissions see no Loads | Mill switch", lambda: expect(pg.locator(".appsw")).to_have_count(0))
    as_person("owner@adityatraders.demo")

    # ================================================= 3.16.1: sign out
    pg.goto(BASE + "#/more"); pg.wait_for_selector("#signOut"); pg.click("#signOut"); pg.wait_for_selector(".appchoices", timeout=10000); pg.wait_for_selector("[data-l]", timeout=5000)
    ok("3.16.1: Sign out goes back to the opening page with the demo logins", lambda: (expect(pg.locator("#nav")).to_be_hidden(), truthy(pg.locator("[data-l]").count() == 8)))
    as_person("owner@adityatraders.demo")
    # ================================================= reset
    pg.goto(BASE + "#/"); pg.wait_for_timeout(300)
    pg.click("#demoReset"); pg.wait_for_selector("#nav:not(.hidden)", timeout=10000); pg.wait_for_timeout(500)
    ok("Reset puts the sample back", lambda: (expect(pg.locator(".tile[data-goto=loaded] .n")).to_have_text("5"), expect(pg.locator(".tile[data-goto=under_loading] .n")).to_have_text("11")))
    ok("no JavaScript errors", lambda: truthy(not errs, errs[:3]))
except Exception as e:
    import traceback; traceback.print_exc(); res.append(False)
finally:
    br.close(); pw.stop(); srv.terminate()
print(f"\n{sum(res)} passed, {len(res) - sum(res)} failed")
sys.exit(0 if all(res) else 1)
