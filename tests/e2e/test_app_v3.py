"""Browser acceptance tests for the master product requirements (app 3.0).
Real app page + real supabase-js + local Supabase stand-in + real migrations on local Postgres.
Phone-sized screens (390 x 844), one browser per person (= separate devices).
Covers acceptance tests 1-10 of the master prompt."""
import json, os, re, subprocess, sys, time, traceback, io, urllib.request
import openpyxl
import psycopg
from pypdf import PdfReader
from playwright.sync_api import sync_playwright, expect
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from config import DSN, SBJS, XLSX, JSPDF, AUTOT, SLIP_IMG, CHROME, reset_db, xl_table

ROOT = os.path.dirname(os.path.abspath(__file__))
PORT = 8765; BASE = f"http://127.0.0.1:{PORT}/app/"
IMG = SLIP_IMG
SHOTS = os.path.join(ROOT, "shots_v3"); os.makedirs(SHOTS, exist_ok=True)
OWNER = ("owner@adityatraders.test", "owner-test-pass")       # local test values only
results = []; console_errors = []


def ok(name, cond, detail=""):
    results.append(bool(cond)); print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  [{detail}]"), flush=True)


def check(name, fn):
    try: fn(); ok(name, True)
    except Exception as e: ok(name, False, str(e).split("\n")[0][:300])


def truthy(v, msg=""):
    if not v: raise AssertionError(msg or repr(v))


def db(sql, params=()):
    with psycopg.connect(DSN, autocommit=True) as c:
        r = c.execute(sql, params); return r.fetchall() if r.description else None


reset_db()
db("insert into auth.users (instance_id,id,aud,role,email) values ('00000000-0000-0000-0000-000000000000','c0000000-0000-0000-0000-000000000001','authenticated','authenticated',%s)", (OWNER[0],))
db("update public.profiles set full_name='Owner' where email=%s", (OWNER[0],))
db("update public.profiles set phone='98480 12345' where email=%s", (OWNER[0],))   # 3.20: the owner's WhatsApp number for the Loaded alert   # 3.12: just "Owner" (one shared login)
json.dump({OWNER[0]: ["c0000000-0000-0000-0000-000000000001", OWNER[1]]}, open("/tmp/e2e_users.json", "w"))
subprocess.run("pkill -f fake_supabase.py", shell=True)
srv = subprocess.Popen([sys.executable, os.path.join(ROOT, "fake_supabase.py"), str(PORT)], env={**os.environ, "FAKE_SB_USERS": "/tmp/e2e_users.json"})
time.sleep(1.2)
pw = sync_playwright().start()
browser = pw.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])


def cdn(route):
    u = route.request.url
    path = SBJS if "jsdelivr" in u else JSPDF if "jspdf.umd" in u else AUTOT if "autotable" in u else XLSX
    route.fulfill(path=path, content_type="text/javascript")


def phone(tag):
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, accept_downloads=True)
    pg = ctx.new_page()
    pg.route("https://cdn.jsdelivr.net/**", cdn); pg.route("https://cdnjs.cloudflare.com/**", cdn)
    pg.route("https://fonts.googleapis.com/**", lambda r: r.fulfill(body="", content_type="text/css"))
    pg.on("dialog", lambda d: d.accept())
    pg.on("pageerror", lambda e: console_errors.append(f"{tag}: {e}"))
    pg.on("console", lambda m: console_errors.append(f"{tag}: {m.text}") if m.type == "error" and "406" not in m.text and "Failed to load resource" not in m.text else None)
    return pg


def login(pg, user, password):
    pg.goto(BASE); pg.click("[data-pick='loads']"); pg.fill("#lUser", user); pg.fill("#lPw", password); pg.click("#lBtn")
    pg.wait_for_selector("#nav:not(.hidden)", timeout=10000); pg.wait_for_timeout(300)


def sheet(pg, values, ok_btn=True):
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
            print("SHEET STUCK:", pg.locator(".sheet h2").all_inner_texts(), pg.locator("#sheetErr").all_inner_texts(), pg.locator(".toast").all_inner_texts(), pg.locator(".sheet").count(), repr(pg.locator("#sf_quantity").evaluate("e=>e.outerHTML + ' VALUE=' + e.value + ' valid=' + e.validity.valid")), db("select id, wood_type, quantity, line_status from public.load_lines order by id")); raise


def shot(pg, name, full=True):
    pg.screenshot(path=os.path.join(SHOTS, name + ".png"), full_page=full)


def wait_load_page(pg):
    pg.wait_for_selector("#stageCard", timeout=10000); pg.wait_for_timeout(250)


try:
    # ============================================================ owner: people
    o = phone("owner"); login(o, *OWNER)
    check("owner home shows GimBooks-style quick actions incl. New load, Expenses, Rates, Team",
          lambda: [expect(o.locator(".qa a", has_text=t)).to_be_visible() for t in ["New load", "Add Truck", "Expenses", "Sawmill rates", "Team"]])
    check("top bar: no '+ New load' and no refresh button (owner, 30 Nov)", lambda: (expect(o.locator("#topNew")).to_have_count(0), expect(o.locator("#refreshBtn")).to_have_count(0)))
    o.goto(BASE + "#/team"); o.wait_for_selector("#addPerson")

    def add_person(role_label, name, login_id, pwd, extra=None):
        o.click("#addPerson"); sheet(o, {"role": role_label})
        sheet(o, {"full_name": name, "login": login_id, "password": pwd, **(extra or {})})
        o.wait_for_selector(f"text={name}", timeout=8000)
    add_person("Accountant", "Accountant", "accounts@adityatraders.test", "acc-test-pass-1")
    for i in range(1, 11):
        add_person("Staff", f"Staff {i}", f"98480{i:05d}", f"staff-test-pass-{i}")
    perms = {r[0]: r[1:] for r in db("select full_name, role, perm_plan, perm_finance, perm_expenses, perm_rates, perm_people from public.profiles where active")}
    check("accountant: bills/payments (views rates and charges); no planning, no rate or charge entry, no people", lambda: truthy(perms["Accountant"] == ("accountant", False, True, False, False, False), perms["Accountant"]))
    check("10 staff with no money permissions", lambda: truthy(sum(1 for k, v in perms.items() if v == ("staff", False, False, False, False, False)) == 10))
    check("only one owner login (shared by Aditya and Bharat)", lambda: truthy(db("select count(*) from public.profiles where role='owner'")[0][0] == 1))
    o.click("#addPerson"); o.wait_for_selector("#sf_role")
    check("Team offers Staff / Mill staff / Accountant / Owner roles only (no separate freight role)", lambda: truthy(o.locator("#sf_role option").all_inner_texts() == ["Staff", "Mill staff", "Accountant", "Owner"], o.locator("#sf_role option").all_inner_texts()))
    o.click("#sheetCancel")
    shot(o, "01_team")

    # owner plans a load (Planning)
    o.goto(BASE + "#/new"); o.wait_for_selector("#lf")
    o.select_option("select[name=party_id]", value="__new"); sheet(o, {"name": "Annapurna Traders", "city": "Koraput", "state": "Odisha"})
    o.fill("input[name=destination]", "Koraput")
    check("owner's load form: Transporter kept, no Capacity in CFT, no reason box", lambda: (expect(o.locator("select[name=transporter_id]")).to_have_count(1), expect(o.locator("input[name=capacity_cft]")).to_have_count(0), expect(o.locator("[name=change_reason]")).to_have_count(0)))
    o.click("#fSave"); o.wait_for_selector("#stageCard", timeout=8000)
    plan_id = db("select id from public.loads where truck_stage='planning'")[0][0]
    check("owner's new load starts in Planning", lambda: expect(o.locator(".sect .pill.s-planning")).to_be_visible())

    # ============================================================ staff: Test 6 (no planning, no money anywhere)
    s = phone("staff"); login(s, "98480 00001", "staff-test-pass-1")
    shot(s, "10_staff_home")
    check("staff home: big 'Add Truck' button, nothing at the top right", lambda: (expect(s.locator("main a.btn", has_text="+ Add Truck")).to_be_visible(), truthy(s.locator("main a.btn", has_text="+ Add Truck").first.get_attribute("href") == "#/register"), expect(s.locator("#topNew")).to_have_count(0)))
    check("3.12: staff home is Add Truck, Under loading and Loaded only (no 'Loads by stage', no 'Pending documents', no quick actions)", lambda: (truthy(s.locator("main .sect h3").all_inner_texts() == ["Under loading", "Loaded"], s.locator("main .sect h3").all_inner_texts()),
        expect(s.locator(".tile")).to_have_count(0), expect(s.locator(".banner.amber")).to_have_count(0), expect(s.locator(".qa")).to_have_count(0)))
    check("3.5: staff have no Updates tab, no 'Latest updates' and no 'to check' banner", lambda: (expect(s.locator("#navUpdates")).to_be_hidden(), expect(s.locator("#homeFeed")).to_have_count(0), expect(s.locator(".banner.red")).to_have_count(0)))
    s.goto(BASE + "#/updates"); s.wait_for_timeout(500)
    check("3.5: staff opening the Updates address are sent home", lambda: truthy(s.url.endswith("#/"), s.url))
    check("T6 staff home: no Planning or Truck fixed tiles", lambda: (expect(s.locator(".tile[data-goto=planning]")).to_have_count(0), expect(s.locator(".tile[data-goto=truck_fixed]")).to_have_count(0)))
    check("T6 staff home: no New load / Expenses / Rates / Parties actions, no money tiles", lambda: (expect(s.locator(".qa a", has_text="New load")).to_have_count(0), expect(s.locator(".qa a", has_text="Expenses")).to_have_count(0), expect(s.locator(".qa a", has_text="Sawmill rates")).to_have_count(0), expect(s.locator(".tile.money")).to_have_count(0)))
    s.goto(BASE + "#/loads"); s.wait_for_selector(".chip")
    check("T6 staff load filters have no Planning / Truck fixed", lambda: (expect(s.locator("[data-f=planning]")).to_have_count(0), expect(s.locator("[data-f=truck_fixed]")).to_have_count(0)))
    check("3.12: staff filters are All, Under loading and Loaded only", lambda: truthy(s.locator(".chip").evaluate_all("els => els.map(e => e.firstChild.textContent)") == ["All", "Under loading", "Loaded"], s.locator(".chip").all_inner_texts()))
    check("T6 the owner's Planning load is not on staff phones", lambda: expect(s.locator(".loadc")).to_have_count(0))
    for path, name in [("#/new", "Add Truck"), ("#/expenses", None), ("#/rates", None), ("#/team", None), ("#/parties", "Mills")]:
        s.goto(BASE + path); s.wait_for_timeout(500)
        check(f"T6 staff opening {path} is sent away", lambda: truthy(("#/register" in s.url if name == "Add Truck" else ("#/mills" in s.url if name == "Mills" else s.url.endswith("#/"))), s.url))
    s.goto(BASE + f"#/load/{plan_id}"); s.wait_for_timeout(700)
    check("T6 staff cannot open the Planning load by its address", lambda: expect(s.locator("text=not available to you")).to_be_visible())

    # ============================================================ staff: Test 1 / 2 (driver photo compulsory; licence and C-Book optional)
    s.goto(BASE + "#/register"); s.wait_for_selector("#lf")
    check("Add Truck form: no Capacity in CFT, no Transporter, no reason box", lambda: (expect(s.locator("input[name=capacity_cft]")).to_have_count(0), expect(s.locator("select[name=transporter_id]")).to_have_count(0), expect(s.locator("[name=change_reason]")).to_have_count(0)))
    s.fill("input[name=vehicle_no]", "ap 39 tb 5678"); s.click("[data-seg=capacity_t] button[data-v='35']")
    s.fill("input[name=driver_name]", "Sankar"); s.fill("input[name=driver_phone]", "9876543210")
    s.click("#fSave"); s.wait_for_timeout(700)
    check("T1 without the photo: red 'Driver photo with truck is mandatory.'", lambda: (expect(s.locator("#regMust")).to_be_visible(), expect(s.locator("#regMust")).to_contain_text("Driver photo with truck is mandatory."), truthy(s.locator("#regMust").evaluate("e => getComputedStyle(e).borderColor") == "rgb(198, 40, 40)")))
    check("T1 photo section highlighted red; nothing saved", lambda: (truthy("req" in s.locator("#reg-driver").get_attribute("class")), truthy(db("select count(*) from public.loads where vehicle_no='AP39TB5678'")[0][0] == 0)))
    check("T2 licence and C-Book show 'Not Provided'", lambda: (expect(s.locator("#reg-licence-st")).to_have_text("Not Provided"), expect(s.locator("#reg-cbook-st")).to_have_text("Not Provided")))
    shot(s, "11_register_missing_photo")
    check("3.11: the driver photo offers Take photo (camera) and Upload (from the phone)", lambda: (expect(s.locator("#reg-driver label.btn")).to_have_text(["Take photo", "Upload"]),
        truthy(s.locator("#reg-driver-in").get_attribute("capture") == "environment" and s.locator("#reg-driver-up").get_attribute("capture") is None and s.locator("#reg-driver-up").get_attribute("accept") == "image/*")))
    s.set_input_files("#reg-driver-up", IMG); s.wait_for_timeout(200)
    check("T1 after choosing the photo (uploaded from the phone) the warning goes", lambda: (expect(s.locator("#regMust")).to_be_hidden(), expect(s.locator("#reg-driver-st")).to_have_text("Ready to upload")))
    s.click("#fSave"); wait_load_page(s)
    check("3.11: on the truck's page the driver photo also has Retake photo and Upload", lambda: (expect(s.locator("#doc-driver label.btn")).to_have_text(["Retake photo", "Upload"]), truthy(s.locator("#doc-driver input[capture]").count() == 1 and s.locator("#doc-driver input:not([capture])").count() == 1)))
    L = db("select id, truck_stage from public.loads where vehicle_no='AP39TB5678'")[0]; LID = L[0]
    check("T2 staff proceeds without licence or C-Book; truck saved straight at Under loading (no Going to load)", lambda: truthy(L[1] == "under_loading", L))
    check("staff get one big next-step button: Add sawmill", lambda: (expect(s.locator("#nextStep")).to_have_text("Add sawmill"), expect(s.locator("#nextStage")).to_have_count(0)))
    check("T1 driver photo stored with the truck", lambda: truthy(db("select count(*) from public.load_files where load_id=%s and kind='Driver with truck'", (LID,))[0][0] == 1))
    check("T2 load page: licence and C-Book 'Not Provided' in grey", lambda: (expect(s.locator("#doc-licence .st")).to_have_text("Not Provided"), expect(s.locator("#doc-cbook .st")).to_have_text("Not Provided"), truthy("na" in s.locator("#doc-licence").get_attribute("class"))))

    # accountant opens the new truck once (her "last checked" point), on her own phone
    a = phone("accountant"); login(a, "accounts@adityatraders.test", "acc-test-pass-1")
    a.goto(BASE + f"#/load/{LID}"); wait_load_page(a); a.click("#chk"); a.wait_for_selector("text=Marked as checked")

    # ============================================================ Test 3 (3 sawmills, several items)
    def add_alloc(name, shows=None):
        s.click("#addAlloc"); s.wait_for_selector("#sf_mill_name")
        if name == "Sawmill A":
            check("3.14: Add sawmill asks only the Party name (no owner name, no notes, no reason)", lambda: (truthy(s.locator(".sheet .f > span").all_inner_texts() == ["Party name"], s.locator(".sheet .f > span").all_inner_texts()), expect(s.locator("#sf_owner_name")).to_have_count(0)))
            shot(s, "12a_add_sawmill")
        sheet(s, {"mill_name": name})
        s.wait_for_selector(f".alloc:has-text('{shows or name}')", timeout=8000); s.wait_for_timeout(300)

    def add_item(mill, vals):
        s.locator(f".alloc:has-text('{mill}') [data-additem]").click(); sheet(s, vals); s.wait_for_timeout(500); wait_load_page(s)
    db("with m as (insert into public.sawmills (name, place, area) values ('Sawmill B','Peddapuram','East Godavari') returning id) insert into public.sawmill_contacts (sawmill_id, contact_name, phone) select id, 'Ramana', '9440012345' from m")   # a mill the office already saved
    add_alloc("Sawmill A")
    add_alloc("  sawmill b ", "Sawmill B")   # saved name typed loosely: that sawmill is used (staff do not get its saved owner name)
    add_alloc("Sawmill C")
    # 3.13 (owner, 3 Dec 2026): wood type, item description, then Load for: Rajasthan (Small, Medium, Large at once) or Others
    s.locator(".alloc:has-text('Sawmill A') [data-additem]").click(); s.wait_for_selector("#sf_wood_type")
    vis = lambda: s.locator(".sheet .f:visible > span").all_inner_texts()
    check("3.13: Add wood item opens with wood type, item description, then Load for (Rajasthan / Others), then unit", lambda: (truthy(vis() == ["Wood type", "Item description", "Load for", "Unit"], vis()),
        truthy(s.locator(".sheet [data-seg=market]").all_inner_texts() == ["Rajasthan", "Others"], s.locator(".sheet [data-seg=market]").all_inner_texts()), expect(s.locator("#sf_size_grade")).to_have_count(0)))
    s.fill("#sf_wood_type", "Country Wood"); s.click("#sheetOk"); s.wait_for_timeout(250)
    check("3.13: Rajasthan or Others must be chosen", lambda: (expect(s.locator("#sheetErr")).to_have_text("Choose Rajasthan or Others."), expect(s.locator(".sheet")).to_be_visible()))
    s.click(".sheet [data-seg=market][data-v=rajasthan]"); s.wait_for_timeout(150)
    check("3.13: Rajasthan shows Small, Medium and Large together (no single quantity box, no pieces boxes)", lambda: (truthy(vis() == ["Wood type", "Item description", "Load for", "Quantity for each size", "Unit"], vis()),
        truthy(s.locator(".sheet .sizes3 label > span").all_inner_texts() == ["Small", "Medium", "Large"]), truthy(all(s.locator(x).is_visible() for x in ["#sf_sizes", "#sf_sizes_medium", "#sf_sizes_large"])),
        expect(s.locator(".sheet .drow .dp")).to_be_hidden(), expect(s.locator(".sheet [data-v=rajasthan]")).to_have_attribute("aria-pressed", "true"),
        truthy(s.evaluate("document.activeElement.id") == "sf_sizes", s.evaluate("document.activeElement.id"))))
    s.click("#sheetOk"); s.wait_for_timeout(250)
    check("3.13: Rajasthan needs at least one size quantity", lambda: expect(s.locator("#sheetErr")).to_have_text("Rajasthan: enter the quantity for at least one size."))
    shot(s, "22b_rajasthan_sizes", False)
    s.fill("#sf_sizes_large", "700"); s.fill("#sf_sizes_medium", "200"); s.click("#sheetOk"); s.wait_for_selector(".sheet", state="detached", timeout=8000); wait_load_page(s)
    check("3.13: one Add item with Medium 200 and Large 700 saves two wood items, one per size", lambda: truthy(db("select size_grade, quantity::float, unit, details from public.load_lines a join public.load_allocations b on b.id=a.allocation_id join public.sawmills m on m.id=b.sawmill_id where m.name='Sawmill A' order by a.id") == [("medium", 200.0, "CFT", None), ("large", 700.0, "CFT", None)]))
    check("3.13: the toast says two items were added", lambda: expect(s.locator(".toast")).to_contain_text("2 items added (one per size)"))
    s.locator(".alloc:has-text('Sawmill B') [data-additem]").click(); s.wait_for_selector("#sf_wood_type")
    s.fill("#sf_wood_type", "Acacia"); s.click(".sheet [data-seg=market][data-v=others]"); s.wait_for_timeout(150)
    check("3.13: Others shows no sizes, only Quantity, and the description boxes keep their pieces", lambda: (truthy(vis() == ["Wood type", "Item description", "Load for", "Quantity", "Unit"], vis()), expect(s.locator(".sheet .drow .dp")).to_be_visible()))
    s.fill("#sf_quantity", "200"); s.click("#sheetOk"); s.wait_for_timeout(250)
    check("3.13: Others needs the item description", lambda: (expect(s.locator("#sheetErr")).to_have_text("Others: write what it is in Item description (e.g. Firewood – round cutting)."), expect(s.locator(".sheet")).to_be_visible()))
    check("units without Quintal and Kg", lambda: truthy(s.locator("#sf_unit option").all_inner_texts() == ["CFT", "CBM", "RFT", "SFT", "Tons", "Pieces"], s.locator("#sf_unit option").all_inner_texts()))
    s.fill("#sf_details", "Round pieces"); s.click("#sheetOk"); s.wait_for_selector(".sheet", state="detached", timeout=8000); wait_load_page(s)
    # 3.8: one item, several descriptions, each with its number of pieces (an Others item)
    s.locator(".alloc:has-text('Sawmill C') [data-additem]").click(); s.wait_for_selector("#sf_wood_type")
    s.fill("#sf_wood_type", "Teak"); s.click(".sheet [data-seg=market][data-v=others]"); s.fill("#sf_quantity", "100"); s.select_option("#sf_unit", label="Pieces")
    s.fill("#sf_details", "6 ft × 5 in"); s.locator(".drow .dp").nth(0).fill("20")
    s.click("#sf_details_add"); s.locator(".drow .dd").nth(1).fill("4 ft round"); s.locator(".drow .dp").nth(1).fill("12")
    s.click("#sf_details_add"); s.locator(".drow .dp").nth(2).fill("5"); s.click("#sheetOk"); s.wait_for_timeout(250)
    check("3.8: pieces without a description are refused (the form stays open)", lambda: (expect(s.locator("#sheetErr")).to_have_text("Write the description for the 5 pieces."), expect(s.locator(".sheet")).to_be_visible()))
    s.locator(".drow .dx").nth(2).click()
    check("3.8: '+ Add description' adds a line and × removes it", lambda: truthy(s.locator(".drow").count() == 2, s.locator(".drow").count()))
    shot(s, "22c_item_descriptions", False)
    s.click("#sheetOk"); s.wait_for_selector(".sheet", state="detached", timeout=8000); wait_load_page(s)
    check("3.13: an Others item keeps its description and no size", lambda: truthy(db("select size_grade, dimensions from public.load_lines where wood_type='Acacia'") == [(None, "Round pieces")]))
    check("3.8: the item keeps each description with its pieces (and one text for older phones)", lambda: truthy(db("select size_grade, details, dimensions from public.load_lines where wood_type='Teak'") == [(None, [{"d": "6 ft × 5 in", "pcs": 20}, {"d": "4 ft round", "pcs": 12}], "6 ft × 5 in – 20 pcs; 4 ft round – 12 pcs")]))
    check("3.13: the items show 'Others', each description with its pieces, and the pieces total", lambda: (expect(s.locator(".alloc:has-text('Sawmill B') .item")).to_contain_text("Others"), expect(s.locator(".alloc:has-text('Sawmill B') .item .dets")).to_contain_text("Round pieces"),
        expect(s.locator(".alloc:has-text('Sawmill C') .item .dets li").nth(0)).to_have_text("6 ft × 5 in · 20 pcs"), expect(s.locator(".alloc:has-text('Sawmill C') .item .dets li").nth(1)).to_have_text("4 ft round · 12 pcs"), expect(s.locator(".alloc:has-text('Sawmill C') .item .dets")).to_contain_text("Total in descriptions")))
    # editing a Rajasthan item opens with Rajasthan pressed and its own size filled in
    s.locator(".alloc:has-text('Sawmill A') .item:has-text('Large') [data-item]").first.click(); s.wait_for_selector("#sf_sizes_large")
    check("3.13: editing a Rajasthan item shows Rajasthan pressed and its size filled in", lambda: (expect(s.locator(".sheet [data-v=rajasthan]")).to_have_attribute("aria-pressed", "true"),
        truthy(s.input_value("#sf_sizes_large") == "700" and s.input_value("#sf_sizes") == "" and s.input_value("#sf_sizes_medium") == "")))
    s.click("#sheetCancel"); s.wait_for_timeout(150)
    s.locator(".alloc:has-text('Sawmill C') [data-additem]").click(); sheet(s, {"wood_type": "Sandalwood", "market": "rajasthan", "sizes": "1", "unit": "CFT"}, ok_btn=False)
    s.click("#sheetOk"); s.wait_for_timeout(500)
    check("staff must pick a saved wood type (cannot invent one)", lambda: expect(s.locator(".toast")).to_contain_text("Choose a wood type from the list"))
    s.click("#sheetCancel") if s.locator("#sheetCancel").count() else None
    counts = db("select (select count(*) from public.loads where vehicle_no='AP39TB5678'), (select count(*) from public.load_allocations where load_id=%s), (select count(*) from public.load_lines where load_id=%s)", (LID, LID))[0]
    check("T3 one truck trip, 3 sawmills, 4 wood items (no duplicate trucks)", lambda: truthy(counts == (1, 3, 4), counts))
    check("T3 a new party name becomes a saved sawmill (no owner name or contact from the truck form)", lambda: truthy(db("select c.contact_name, a.owner_name from public.load_allocations a join public.sawmills s on s.id=a.sawmill_id left join public.sawmill_contacts c on c.sawmill_id=s.id where s.name='Sawmill A'") == [(None, None)]))
    check("T3 a saved name typed loosely reuses that sawmill (no duplicate); staff do not get its saved owner name", lambda: truthy(db("select count(distinct s.id), max(a.owner_name) from public.sawmills s left join public.load_allocations a on a.sawmill_id=s.id where lower(s.name)='sawmill b'")[0] == (1, None)))
    check("3.14: staff's sawmill cards show no owner line, saved owner name or phone", lambda: (expect(s.locator(".alloc .sub")).to_have_count(0), expect(s.locator("main")).not_to_contain_text("Ramana"), expect(s.locator("main")).not_to_contain_text("9440012345")))
    check("T3 load summary keeps CFT and Pieces apart", lambda: truthy(db("select qty_summary from public.v_loads where id=%s", (LID,))[0][0] == "1,100 CFT + 100 Pieces"))
    shot(s, "12_staff_sawmills")
    # 3.8: Save load is the first button; 3.24 (owner, 8 Dec 2026): for staff it is followed by Change stage to Loaded, no Share on WhatsApp
    check("3.24: 'Save load' is the first button, then 'Change stage to Loaded'", lambda: truthy(s.locator("#saveLoad + #loadDone").count() == 1 and s.locator("#saveLoad").inner_text() == "Save load" and s.locator("text=Share on WhatsApp").count() == 0))
    s.click("#saveLoad"); s.wait_for_url("**#/loads", timeout=8000)
    check("3.8: Save load confirms and returns to the loads list", lambda: expect(s.locator(".toast")).to_contain_text(" saved."))
    s.goto(BASE + f"#/load/{LID}"); wait_load_page(s)

    # ============================================================ each sawmill's arrival is recorded when it is added
    check("each sawmill's arrival time is recorded when staff add it", lambda: truthy(db("select count(*) from public.load_allocations where load_id=%s and reached_at is not null", (LID,))[0][0] == 3))
    check("next step: loading done at the first sawmill", lambda: expect(s.locator("#nextStep")).to_have_text("Loading done at Sawmill A"))
    allocs = {r[1]: r[0] for r in db("select a.id, s.name from public.load_allocations a join public.sawmills s on s.id=a.sawmill_id where a.load_id=%s", (LID,))}

    # ============================================================ Test 5 (weigh slip at the end of loading at each sawmill)
    check("T5 three sawmills → three weigh-slip sections, each 'Not Uploaded'", lambda: (expect(s.locator(".slip")).to_have_count(3), expect(s.locator(".slip .na-pill")).to_have_count(3)))

    def loading_done(mill, slip=True):
        s.locator(f".alloc:has-text('{mill}') [data-ldone]").click()
        vals = {}
        if slip: vals["slip"] = IMG
        sheet(s, vals); s.wait_for_selector(f".alloc:has-text('{mill}') .ok-pill:has-text('Loading done')", timeout=10000); wait_load_page(s)
    s.locator(".alloc:has-text('Sawmill A') [data-ldone]").click(); s.wait_for_selector(".sheet")
    check("3.19.1: 'Loading done' offers the weigh slip as optional (owner, 6 Dec 2026)", lambda: expect(s.locator(".sheet")).to_contain_text("Weigh slip photo (optional)"))
    check("3.12: 'Loading done' has no net weight box (only the slip photo)", lambda: (expect(s.locator("#sf_slip_net_weight_t")).to_have_count(0), expect(s.locator(".sheet")).not_to_contain_text("Net weight")))
    s.click("#sheetCancel"); s.wait_for_timeout(300)
    loading_done("Sawmill A")
    s.set_input_files(f"#slip-{allocs['Sawmill A']}", IMG); s.wait_for_selector(f".slip[data-slipfor='{allocs['Sawmill A']}'] .ok-pill:has-text('2 uploaded')", timeout=10000); wait_load_page(s)
    loading_done("Sawmill B")
    check("T5 Sawmill C still shows 'Not Uploaded'", lambda: expect(s.locator(f".slip[data-slipfor='{allocs['Sawmill C']}'] .na-pill")).to_have_text("Not Uploaded"))
    check("3.19.1: the weigh slips card says slips are optional; nothing waits for them", lambda: (expect(s.locator(".card:has(h3:has-text('Weigh slips'))")).to_contain_text("Optional"), expect(s.locator(".pill", has_text="weigh slip")).to_have_count(0)))
    loading_done("Sawmill C")
    slips = dict(db("select s.name, count(f.id) from public.load_allocations a join public.sawmills s on s.id=a.sawmill_id left join public.load_files f on f.allocation_id=a.id and f.kind='Weigh slip' where a.load_id=%s group by s.name", (LID,)))
    check("T5 each slip is linked to its own sawmill (A: 2, B: 1, C: 1)", lambda: truthy(slips == {"Sawmill A": 2, "Sawmill B": 1, "Sawmill C": 1}, slips))
    check("loading done marks every item of that sawmill done", lambda: truthy(db("select count(*) filter (where line_status='done'), count(*) from public.load_lines where load_id=%s", (LID,))[0] == (4, 4)))
    shot(s, "13_weigh_slips")
    check("next step: Change stage to Loaded", lambda: expect(s.locator("#nextStep")).to_have_text("Change stage to Loaded"))
    check("3.24: staff see Save load and Change stage to Loaded at the end, no Share on WhatsApp", lambda: (expect(s.locator("#saveLoad")).to_be_visible(), expect(s.locator("#loadDone")).to_have_text("Change stage to Loaded"), expect(s.locator("a.wa", has_text="Share on WhatsApp")).to_have_count(0)))
    s.click("#saveLoad"); s.wait_for_selector(".sheet")
    check("3.24: Save load asks if the loading is finished (Yes, change to Loaded / Not yet, just save)", lambda: (expect(s.locator(".sheet h2")).to_have_text("Is the loading finished?"), expect(s.locator("#sheetOk")).to_have_text("Yes, change to Loaded"), expect(s.locator("#sheetCancel")).to_have_text("Not yet, just save")))
    s.click("#sheetCancel"); s.wait_for_url("**#/loads", timeout=8000)
    check("3.24: 'Not yet, just save' saves and leaves the stage at Under loading", lambda: truthy(db("select truck_stage from public.loads where id=%s", (LID,))[0][0] == "under_loading"))
    s.goto(BASE + f"#/load/{LID}"); wait_load_page(s)
    s.click("#loadDone"); s.wait_for_selector(".sheet")
    check("3.24: Change stage to Loaded asks once", lambda: (expect(s.locator(".sheet h2")).to_contain_text("Change stage to Loaded"), expect(s.locator("#sheetOk")).to_have_text("Change to Loaded")))
    o_vis = s.locator(".sheet .f").count(); sheet(s, {}); s.wait_for_selector(".sect .pill.s-loaded", timeout=8000); wait_load_page(s)
    # 3.20 (owner, 7 Dec 2026): at Loaded, WhatsApp opens to the owner with the message written; no money, no party
    s.wait_for_selector(".sheet a.wa", timeout=8000)
    wa = s.locator(".sheet a.wa").first.get_attribute("href")
    from urllib.parse import unquote
    wtxt = unquote(wa.split("?text=", 1)[1]) if "?text=" in wa else ""
    check("3.20: at Loaded a WhatsApp button to the owner's number opens with the load written", lambda: truthy(wa.startswith("https://wa.me/919848012345?text=") and "Truck Loaded" in wtxt and "Sawmill A" in wtxt and "Sawmill C" in wtxt, wa[:200]))
    check("3.24: the owner's message has a link to the load's PDF", lambda: truthy(f"#/load/{LID}/pdf" in wtxt, wtxt))
    check("3.20: the alert has no money and no party", lambda: truthy(not [w for w in ["₹", "Rate", "Amount", "GST", "Annapurna"] if w in wtxt], wtxt))
    s.click(".sheet [data-close]"); s.wait_for_timeout(200)
    check("staff load the truck: Loaded, no kata net weight asked (3.12)", lambda: truthy(db("select truck_stage, net_weight_t from public.loads where id=%s", (LID,))[0] == ("loaded", None) and o_vis == 0, o_vis))
    check("3.12: staff stop at Loaded: no next step to In transit, 'Loading completed' shown", lambda: (expect(s.locator("#nextStep")).to_have_count(0), expect(s.locator("main")).to_contain_text("Loading completed"), expect(s.locator(".stepper .step")).to_have_text(["Under loading", "Loaded"])))
    s.click("#setStage"); s.wait_for_selector("#sf_stage")
    check("3.12: staff can choose only Under loading or Loaded", lambda: truthy(s.locator("#sf_stage option").all_inner_texts() == ["Under loading", "Loaded"], s.locator("#sf_stage option").all_inner_texts()))
    s.click("#sheetCancel"); s.wait_for_timeout(200)
    check("3.12: no kata net weight anywhere on the staff's truck page", lambda: expect(s.locator("main")).not_to_contain_text("Kata"))
    s.goto(BASE + "#/"); s.wait_for_selector("main .sect h3:has-text('Under loading')"); s.wait_for_timeout(300)
    check("3.12: the loaded truck moves to the staff's 'Loaded' list (purple)", lambda: (truthy(s.locator("main .loadc").count() == 1), expect(s.locator("main .loadc .pill.s-loaded")).to_be_visible(), truthy(s.locator("main .loadc .pill.s-loaded").evaluate("e => getComputedStyle(e).color") == "rgb(91, 33, 182)")))
    shot(s, "15_staff_home_loaded", False)
    s.goto(BASE + f"#/load/{LID}"); wait_load_page(s)

    # ============================================================ owner enters freight and other charges (Test 7)
    o.goto(BASE + f"#/load/{LID}"); wait_load_page(o)
    check("3.14: the owner sees Sawmill B's saved owner name on the truck (from Mills), staff do not", lambda: (expect(o.locator(".alloc:has-text('Sawmill B') .sub")).to_have_text("Owner: Ramana"), expect(o.locator(".alloc:has-text('Sawmill A') .sub")).to_have_count(0)))
    o.click("#addExp"); sheet(o, {"cost_type": "Truck Freight", "amount": "95000", "paid_to": "Sri Sai Transport"}); wait_load_page(o)
    o.click("#addExp"); sheet(o, {"cost_type": "Hamali / Loading", "amount": "6000", "allocation_id": "Sawmill A", "receipt": IMG})
    o.wait_for_selector(".tot:has-text('Hamali / Loading')", timeout=10000); wait_load_page(o)
    check("T7 owner records freight and a sawmill-linked charge with receipt", lambda: truthy(db("select count(*), sum(amount), count(receipt_path), count(allocation_id) from public.load_costs where load_id=%s", (LID,))[0] == (2, 101000, 1, 1)))
    shot(o, "20_owner_expenses")

    # ============================================================ owner: rates (Test 9)
    o.goto(BASE + "#/rates"); o.wait_for_selector("#rMill")
    o.select_option("#rMill", label="Sawmill A"); o.wait_for_timeout(500)
    o.click("#rAdd"); sheet(o, {"wood_type": "Country Wood", "size_grade": "Large", "unit": "CFT", "rate": "350", "effective_from": "2026-11-01"}); o.wait_for_timeout(500)
    o.goto(BASE + f"#/load/{LID}"); wait_load_page(o)
    o.locator(".alloc:has-text('Sawmill A') .item:has-text('Large') [data-rate]").click()
    check("T9 rate is suggested from the sawmill's rate card", lambda: (expect(o.locator("#sf_rate")).to_have_value("350")))
    sheet(o, {"adjustment": "-500"}); wait_load_page(o)
    check("item amount 700 × 350 − 500 = ₹2,44,500", lambda: expect(o.locator(".item:has-text('Large') .price")).to_contain_text("₹2,44,500"))
    o.goto(BASE + "#/rates"); o.wait_for_selector("#rAdd"); o.click("#rAdd")
    sheet(o, {"wood_type": "Country Wood", "size_grade": "Large", "unit": "CFT", "rate": "365", "effective_from": "2026-11-20"}); o.wait_for_timeout(600)
    check("T9 new current rate shown, previous rate kept in history", lambda: (expect(o.locator("table.t")).to_contain_text("₹365"), expect(o.locator(".tl", has_text="₹350")).to_be_visible()))
    check("T9 the recorded transaction is unchanged (rate 350, amount 2,44,500)", lambda: truthy(db("select rate::text, (select amount::text from public.v_lines where id=lp.line_id) from public.line_prices lp")[0] == ("350.00", "244500.00")))
    shot(o, "30_owner_rates")

    # ============================================================ Test 4: the loading PDF has no money anywhere
    # 3.20 (owner, 7 Dec 2026): staff get no loading document at all (no preview, no PDF); the owner exports it.
    s.goto(BASE + f"#/load/{LID}"); wait_load_page(s)
    check("3.24: staff see the loading preview again but no PDF button", lambda: (expect(s.locator("#pdfBtn")).to_have_count(0), expect(s.locator("#ownerPdfBtn")).to_have_count(0), expect(s.locator("#docPreview")).to_be_visible(), expect(s.locator("#docPreview")).to_contain_text("TRUCK LOADING")))
    check("3.24: the staff preview has no party, no mill owner and no money", lambda: [expect(s.locator("#docPreview")).not_to_contain_text(w) for w in ["Party", "Owner:", "₹", "Rate"]])
    check("3.20: staff still see the driver photo and weigh slip sections", lambda: (expect(s.locator("main")).to_contain_text("Weigh slips"), expect(s.locator("main")).to_contain_text("Driver")))
    db("update public.parties set phone='94400 55667' where name='Annapurna Traders'")
    db("set session_replication_role = replica; update public.loads set party_id=(select id from public.parties where name='Annapurna Traders') where id=%s; set session_replication_role = origin" % int(LID))
    s.goto(BASE + f"#/load/{LID}/pdf"); s.wait_for_timeout(800)
    check("3.24: the owner's PDF link sends staff back to the plain load page", lambda: truthy(s.url.endswith(f"#/load/{LID}"), s.url))
    o.goto(BASE + f"#/load/{LID}/pdf"); o.reload(); wait_load_page(o)
    check("3.24: the owner's link opens the load at the Export PDF button", lambda: (expect(o.locator("#pdfBtn.pulse")).to_be_visible(), truthy(o.locator("#pdfBtn").evaluate("e => { const r = e.getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; }"))))
    o.goto(BASE + f"#/load/{LID}"); o.reload(); wait_load_page(o)
    with o.expect_download(timeout=20000) as dl:
        o.click("#pdfBtn")
    pdf_path = os.path.join(SHOTS, "staff_loading_details.pdf"); dl.value.save_as(pdf_path)
    text = "\n".join(p.extract_text() for p in PdfReader(pdf_path).pages)
    open(os.path.join(SHOTS, "staff_pdf.txt"), "w").write(text)
    heads = ["Sl. No.", "Saw Mill Name", "Name of Product", "Size", "Quantity", "Unit"]
    pos = [text.find(h) for h in heads]
    check("T4 PDF title is an operational document, not a tax invoice", lambda: truthy("TRUCK LOADING / DISPATCH DETAILS" in text and "not a tax invoice" in text))
    check("T4 PDF columns: Sl. No. first, Saw Mill Name second, then Product, Size, Quantity, Unit", lambda: truthy(all(p >= 0 for p in pos) and pos == sorted(pos), pos))
    check("T4 PDF rows carry sawmill, wood details, size, quantity and unit", lambda: truthy(all(t in text for t in ["Sawmill A", "Sawmill B", "Sawmill C", "Country Wood", "Acacia - Round pieces", "Acacia", "Teak", "Large", "Medium", "Others", "700", "Pieces", "AP39TB5678", "Sankar"]), text[:400]))
    gone = [w for w in ["Kata", "Destination", "Consignor", "Consignee", "Dispatch From", "Driver acknowledgement", "Loading confirmation", "net "] if w in text]
    check("3.12: the PDF has no consignor/consignee blocks, no kata, no destination, no acknowledgement boxes", lambda: truthy(not gone, gone))
    order = [text.find(t) for t in ["Saw Mill Name", "Prepared by", "Driver with truck - Sankar", "Weigh slip - Sawmill A (1 of 2)", "Weigh slip - Sawmill A (2 of 2)", "Weigh slip - Sawmill B", "Weigh slip - Sawmill C"]]
    check("3.12: footer 'Prepared by', then the driver photo, then every weigh slip sawmill by sawmill", lambda: truthy(all(x >= 0 for x in order) and order == sorted(order), order))
    draws = sum(pg.get_contents().get_data().count(b" Do") for pg in PdfReader(pdf_path).pages)
    check("3.17.1: the PDF draws the logo, then 5 photos (driver + 4 weigh slips) after the item table", lambda: truthy(draws == 6, draws))
    check("T4 each sawmill once, its wood Small → Medium → Large (Sawmill A: Medium 200 before Large 700)", lambda: truthy(text.find("Medium 200") < text.find("Large 700"), text[:900]))
    check("3.8: the PDF lists each item description with its pieces under the wood", lambda: truthy("- 6 ft x 5 in - 20 pcs" in text and "- 4 ft round - 12 pcs" in text, text[:1500]))
    check("T4 Sawmill A appears on two rows (two wood items)", lambda: truthy(len(re.findall(r"\n\d+ Sawmill A", "\n" + text)) == 2 or text.count("Sawmill A") >= 3, text.count("Sawmill A")))
    bad = [w for w in ["Rate", "Amount", "GST", "CGST", "SGST", "IGST", "Taxable", "Total", "Balance", "Freight", "Bank", "IFSC", "Payment", "₹", "Rs.", "95,000", "95000", "350", "2,44,500", "6,000"] if w in text]
    check("T4 PDF contains no financial values or financial fields", lambda: truthy(not bad, bad))
    check("3.20: the owner's loading PDF shows the party name and phone", lambda: truthy("Annapurna Traders, Koraput" in text and "Party phone" in text and "94400 55667" in text, text[:700]))

    # 3.12: staff Mills page: name and village/area only
    s.goto(BASE + "#/mills"); s.wait_for_selector("#millSearch")
    check("3.12: staff Mills page shows name and village/area only (no phone, owner, Call, Add, Edit or Ask)", lambda: (expect(s.locator("main")).to_contain_text("Sawmill B"), expect(s.locator("main")).to_contain_text("Peddapuram, East Godavari"),
        expect(s.locator("main")).not_to_contain_text("Ramana"), expect(s.locator("main")).not_to_contain_text("9440012345"), expect(s.locator("main")).not_to_contain_text("Appa Rao"),
        [expect(s.locator(x)).to_have_count(0) for x in ["#addMill", "#askMills", "[data-editmill]", "a[href^='tel:']", "a[href^='#/mill/']"]]))
    s.fill("#millSearch", "peddap"); s.wait_for_timeout(200)
    check("3.12: staff can search mills by name or village", lambda: truthy(s.locator("main .line").count() == 1 and "Sawmill B" in s.locator("main .line").inner_text()))
    shot(s, "14_staff_mills", False)
    s.fill("#millSearch", ""); mid_b = db("select id from public.sawmills where name='Sawmill B'")[0][0]
    s.goto(BASE + f"#/mill/{mid_b}"); s.wait_for_timeout(500)
    check("3.12: staff opening a mill's history are sent to Mills", lambda: truthy(s.url.endswith("#/mills"), s.url))
    s.goto(BASE + f"#/load/{LID}"); wait_load_page(s)
    # staff screens: no money anywhere
    body = s.locator("main").inner_text()
    check("T6 staff load page shows no ₹, rates, freight or expenses", lambda: truthy(not [w for w in ["₹", "Purchase", "Freight", "expense", "Billing", "Payments"] if w in body], [w for w in ["₹", "Purchase", "Freight", "expense", "Billing", "Payments"] if w in body]))
    pr = phone("probe"); pr.goto(BASE); pr.wait_for_selector("[data-pick]")
    leak = pr.evaluate("""async () => {
      const sb = window.supabase.createClient(location.origin, 'local-anon-key', {auth:{storageKey:'probe'}});
      await sb.auth.signInWithPassword({email:'9848000001@staff.adityatraders.in', password:'staff-test-pass-1'});
      const out = {};
      for (const t of ['load_costs','line_prices','load_billing','payments','sawmill_rates','v_balances','expense_categories']) { const r = await sb.from(t).select('*'); out[t] = (r.data||[]).length; }
      const v = await sb.from('v_loads').select('freight_total,costs_total,purchase_total,invoice_total,bill_stage'); out.v_loads_money = (v.data||[]).filter(x => Object.values(x).some(y => y !== null)).length;
      const a = await sb.from('activity').select('visibility,truck_stage'); out.money_or_planning_history = (a.data||[]).filter(x => x.visibility !== 'all' || ['planning','truck_fixed'].includes(x.truck_stage)).length;
      const pl = await sb.from('loads').select('id').eq('truck_stage','planning'); out.planning_loads = (pl.data||[]).length;
      const rc = await sb.storage.from('lorry-files').createSignedUrl('expenses/x.jpg', 60); out.receipt_link = rc.data ? 1 : 0;
      for (const t of ['sawmill_contacts','parties']) { const r = await sb.from(t).select('*'); out[t] = (r.data||[]).length; }
      const va = await sb.from('v_allocations').select('sawmill_phone'); out.alloc_phones = (va.data||[]).filter(x => x.sawmill_phone).length;
      const sm = await sb.from('sawmills').select('*'); out.mill_contact_columns = (sm.data||[]).filter(x => 'phone' in x || 'contact_name' in x).length;
      return out; }""")
    check("T6 through the API staff receive no expenses, rates, bills, payments, balances, money history, planning loads, mill contacts or buyers", lambda: truthy(all(v == 0 for v in leak.values()), leak))

    # ============================================================ accountant: Test 7 / 8
    a.goto(BASE + "#/loads"); a.wait_for_selector(".loadc")
    a.locator(".loadc", has_text="AP39TB5678").click(); wait_load_page(a)
    check("T8 accountant sees the owner's freight, charges and rate in red with who and when", lambda: (expect(a.locator(".tl.new", has_text="Truck Freight").first).to_contain_text("Owner"), expect(a.locator(".tl.new", has_text="purchase rate").first).to_be_visible()))
    check("3.6: the history lists only money entries and updates (no trucks, sawmills, wood items, weigh slips or stage moves)", lambda: [expect(a.locator(".tl", has_text=t)).to_have_count(0) for t in ["Truck at sawmill", "wood item", "Uploaded document", "Added load", "Loading done", "Stage:"]])
    check("T7 accountant sees billing and expenses", lambda: (expect(a.locator("#editBill")).to_be_visible(), expect(a.locator(".tot", has_text="Truck Freight").first).to_be_visible()))
    check("accountant views rates and charges but cannot enter them (owner login only)", lambda: (expect(a.locator(".alloc:has-text('Sawmill A') .item:has-text('Large') .price").first).to_contain_text("₹350"), expect(a.locator("[data-rate]")).to_have_count(0), expect(a.locator("#addExp")).to_have_count(0), expect(a.locator("[data-cost]")).to_have_count(0)))
    check("accountant's truck card has no Transporter row", lambda: expect(a.locator(".kv dt", has_text="Transporter")).to_have_count(0))
    # 3.21 (owner, 7 Dec 2026): the party's name and number on the bill (owner and accountant)
    db("update public.parties set gstin='21ABCDE1234F1Z5' where name='Annapurna Traders'")
    if not db("select 1 from public.load_billing where load_id=%s", (LID,)):
        db("insert into public.load_billing (load_id, invoice_no, invoice_date, sale_unit, sale_qty, sale_rate, gst_mode) values (%s, 'AT-PB-1', current_date, 'CFT', 10, 100, 'none')", (LID,))
    a.goto(BASE + f"#/load/{LID}"); a.reload(); wait_load_page(a)
    check("3.21: the bill shows Billed to: party name, phone and GSTIN", lambda: (expect(a.locator(".kv", has_text="Billed to")).to_contain_text("Annapurna Traders, Koraput"), expect(a.locator(".kv", has_text="Billed to")).to_contain_text("94400 55667"), expect(a.locator(".kv", has_text="Billed to")).to_contain_text("21ABCDE1234F1Z5")))
    a.click("#editBill"); a.wait_for_selector(".sheet")
    check("3.21: the bill form names the party at the top", lambda: expect(a.locator(".sheet p.mut").first).to_contain_text("Billed to Annapurna Traders"))
    a.click("#sheetCancel"); a.wait_for_timeout(200)
    a.goto(BASE + "#/team"); a.wait_for_timeout(500)
    check("T7 accountant without the people permission cannot open Team", lambda: truthy(a.url.endswith("#/"), a.url))
    shot(a, "40_accountant_home")

    # ============================================================ 3.12: owner searches a mill and sees its loads by date
    o.goto(BASE + "#/mills"); o.wait_for_selector("#millSearch")
    check("3.12: the owner's Mills page keeps contacts, Add mill and Ask mills", lambda: (expect(o.locator("main")).to_contain_text("Ramana"), expect(o.locator("#addMill")).to_be_visible(), expect(o.locator("#askMills")).to_be_visible()))
    o.fill("#millSearch", "sawmill a"); o.wait_for_timeout(200)
    check("3.12: searching a mill name narrows the list", lambda: truthy(o.locator("main .line").count() == 1, o.locator("main .line").count()))
    o.locator("main .line a.btn", has_text="Loads by date").click(); o.wait_for_selector("#mhFrom")
    check("3.12: the mill's loads by date show truck, wood, size, quantity and weigh slip", lambda: (expect(o.locator(".loadc").first).to_contain_text("AP39TB5678"), expect(o.locator(".loadc").first).to_contain_text("Country Wood · Large"),
        expect(o.locator(".loadc").first).to_contain_text("700 CFT"), expect(o.locator(".loadc").first.locator(".ok-pill")).to_have_text("2 uploaded"), expect(o.locator("main")).to_contain_text("1 load · 900 CFT")))
    shot(o, "47_mill_history", False)
    o.fill("#mhFrom", "2030-01-01"); o.wait_for_selector("text=No loads from this mill in these dates.", timeout=5000)
    check("3.12: a date range with no loads says so", lambda: expect(o.locator("main")).to_contain_text("0 loads"))
    o.click("#mhAll"); o.wait_for_selector(".loadc")

    # ============================================================ owner completes the load with one note (who and when kept)
    o.goto(BASE + f"#/load/{LID}"); wait_load_page(o)
    check("owner's truck card shows the Transporter row", lambda: expect(o.locator(".kv dt", has_text="Transporter")).to_have_count(1))
    with o.expect_download(timeout=20000) as dl3:
        o.click("#ownerPdfBtn")
    otx = "\n".join(p.extract_text() for p in PdfReader(dl3.value.path()).pages)
    check("owner copy PDF adds Rate and Amount (700 CFT x Rs. 350 - 500 = Rs. 2,44,500)", lambda: truthy("OWNER COPY" in otx and "Rs. 350" in otx and "Rs. 2,44,500" in otx and "Purchase amount" in otx, otx[:1200]))
    o.click("#nextStage"); sheet(o, {}); o.wait_for_selector(".sect .pill.s-in_transit", timeout=8000); wait_load_page(o)
    # 3.8: once dispatched (In transit), the owner keeps the final weigh slip and exports the load
    check("3.8: once dispatched, the owner gets 'Final weigh slip and export', slip not uploaded yet", lambda: (expect(o.locator("#endCard")).to_be_visible(), expect(o.locator("#endCard .na-pill")).to_have_text("Not Uploaded")))
    o.set_input_files("#finalPick", SLIP_IMG); o.wait_for_selector("#endCard .ok-pill", timeout=10000); wait_load_page(o)
    check("3.8: the owner uploads the final weigh slip into its own folder", lambda: truthy(db("select kind, storage_path like 'final/%%' from public.load_files where load_id=%s and kind='Final weigh slip'", (LID,)) == [("Final weigh slip", True)]))
    check("3.8: the final slip is not repeated under 'Other photos'", lambda: expect(o.locator(".card:has(h3:has-text('Other photos')) .cap", has_text="Final weigh slip")).to_have_count(0))
    o.locator("#endCard").scroll_into_view_if_needed(); shot(o, "46_final_slip_export", False)
    with o.expect_download(timeout=30000) as dl4:
        o.click("#endPdf")
    end_pdf = PdfReader(dl4.value.path()); etx = "\n".join(p.extract_text() for p in end_pdf.pages)
    check("3.8: Export PDF is the owner copy with rates, and the final weigh slip on the last page", lambda: truthy("OWNER COPY" in etx and "Rs. 350" in etx and "1 uploaded (on the last page)" in etx and "Final weigh slip" in end_pdf.pages[-1].extract_text() and end_pdf.pages[-1].get_contents().get_data().count(b' Do') == 1, etx[-700:]))
    with o.expect_download(timeout=30000) as dl5:
        o.click("#endXlsx")
    xl_path = os.path.join(SHOTS, "load_export.xlsx"); dl5.value.save_as(xl_path)
    wb = openpyxl.load_workbook(xl_path, data_only=True); items = [" ".join(str(c) for c in r) for r in wb["Owner copy"].values]
    check("3.26: Export Excel is the owner copy (this load's items with their descriptions and rates) plus its documents, history, expenses and payments; no business-wide balances", lambda: truthy({"Owner copy", "Piece tally", "Documents", "Change history", "Expenses", "Payments"} <= set(wb.sheetnames) and "Balances" not in wb.sheetnames
        and any("6 ft × 5 in – 20 pcs" in r and "4 ft round – 12 pcs" in r for r in items) and any("Purchase amount" in r for r in items), (wb.sheetnames, items[:14])))
    check("3.8: ...and its Documents sheet lists the final weigh slip", lambda: truthy(any("Final weigh slip" in [str(c) for c in r] for r in wb["Documents"].values)))
    a.goto(BASE + f"#/load/{LID}"); a.reload(); wait_load_page(a)
    check("3.8: the accountant sees the final slip and both exports, but cannot upload it", lambda: (expect(a.locator("#endCard .ok-pill")).to_have_text("1 uploaded"), expect(a.locator("#endPdf")).to_be_visible(), expect(a.locator("#endXlsx")).to_be_visible(), expect(a.locator("#finalPick")).to_have_count(0)))
    s.goto(BASE + f"#/load/{LID}"); s.reload(); wait_load_page(s)
    check("3.12: after the truck leaves, staff still see it as Loaded, with no Change stage and no Edit", lambda: (expect(s.locator(".sect .pill.s-loaded")).to_be_visible(), expect(s.locator(".pill.s-in_transit")).to_have_count(0),
        expect(s.locator("#setStage")).to_have_count(0), expect(s.locator(f"a[href='#/edit/{LID}']")).to_have_count(0)))
    check("3.8: staff do not get the end card or the final slip on screen", lambda: (expect(s.locator("#endCard")).to_have_count(0), expect(s.locator("main")).not_to_contain_text("Final weigh slip")))
    fpath = db("select storage_path from public.load_files where kind='Final weigh slip'")[0][0]
    pr2 = phone("probe2"); pr2.goto(BASE); pr2.wait_for_selector("[data-pick]")
    sleak = pr2.evaluate("""async (path) => {
      const sb = window.supabase.createClient(location.origin, 'local-anon-key', {auth:{storageKey:'probe2'}});
      await sb.auth.signInWithPassword({email:'9848000001@staff.adityatraders.in', password:'staff-test-pass-1'});
      const r = await sb.from('load_files').select('id').eq('kind', 'Final weigh slip');
      const u = await sb.storage.from('lorry-files').createSignedUrl(path, 60);
      const ins = await sb.from('load_files').insert({load_id: %d, kind: 'Final weigh slip', storage_path: 'final/x.jpg'});
      return {rows: (r.data || []).length, link: u.data ? 1 : 0, insert: ins.error ? ins.error.message : 'saved'}; }""" % LID, fpath)
    check("3.8: through the API staff get neither the final slip row nor its file, and cannot add one", lambda: truthy(sleak["rows"] == 0 and sleak["link"] == 0 and "Only the owner" in sleak["insert"], sleak))
    o.click("#nextStage"); sheet(o, {}); o.wait_for_selector(".sect .pill.s-delivered", timeout=8000); wait_load_page(o)
    o.click("#nextStage"); o.wait_for_selector("#sf_change_reason")
    check("the owner's last step, Completed, asks for one optional note", lambda: truthy(o.locator(".sheet .f > span").all_inner_texts() == ["Note (optional)"], o.locator(".sheet .f > span").all_inner_texts()))
    sheet(o, {"change_reason": "Approved by Aditya, all pieces received"}); o.wait_for_selector(".sect .pill.s-completed", timeout=8000); wait_load_page(o)
    check("completed load shows who completed it, when, and the note", lambda: (expect(o.locator("#doneNote")).to_contain_text("Completed by"), expect(o.locator("#doneNote")).to_contain_text("Approved by Aditya, all pieces received")))
    shot(o, "45_completed_note")
    a.goto(BASE + f"#/load/{LID}"); a.reload(); wait_load_page(a)
    check("the accountant sees the completion line; she cannot complete or reopen", lambda: (expect(a.locator("#doneNote")).to_contain_text("Approved by Aditya"), expect(a.locator("#nextStage")).to_have_count(0)))
    s.goto(BASE + f"#/load/{LID}"); s.reload(); wait_load_page(s)
    check("staff see no history or completion line, and no next step after delivery", lambda: (expect(s.locator("#doneNote")).to_have_count(0), expect(s.locator(".tl")).to_have_count(0), expect(s.locator("#nextStep")).to_have_count(0)))

    # ============================================================ Test 10: two devices, one database
    s.goto(BASE + f"#/load/{LID}"); wait_load_page(s)
    s.fill("#noteText", "Tarpaulin tied, leaving at 6 pm"); s.click("#noteForm button")
    try: s.wait_for_selector("text=Update sent to the office", timeout=10000)
    except Exception: print("NOTE FAIL", s.locator(".toast").all_inner_texts(), s.url, db("select actor, reason from public.activity where action='note'"), s.locator("#noteText").input_value(), s.locator("#noteForm button").count()); shot(s, "zz_note_fail"); raise
    o.goto(BASE + "#/updates"); o.wait_for_selector(".tl")
    check("T10 a staff update on one phone appears on the owner's phone", lambda: expect(o.locator(".tl").first).to_contain_text("Tarpaulin tied"))
    # 3.10: every update names the truck and the sawmill (party) it is about
    w = lambda t: o.locator("#upList .tl", has_text=t).first.locator(".where").inner_text()
    check("3.10: a charge for one sawmill is labelled with the truck and that sawmill only", lambda: truthy(w("Hamali / Loading").startswith("AP39TB5678 · Sawmill A") and "Sawmill B" not in w("Hamali / Loading"), w("Hamali / Loading")))
    check("3.10: a wood item's rate is labelled with the truck and its sawmill", lambda: truthy(w("purchase rate").startswith("AP39TB5678 · Sawmill A") and "Sawmill C" not in w("purchase rate"), w("purchase rate")))
    check("3.10: truck-level updates (freight, staff note) name the truck and every sawmill on it", lambda: truthy(all(all(x in w(t) for x in ["AP39TB5678", "Sawmill A", "Sawmill B", "Sawmill C", "L-0002"]) for t in ["Truck Freight", "Tarpaulin tied"]), (w("Truck Freight"), w("Tarpaulin tied"))))
    shot(o, "51_updates_labelled", False)
    o.goto(BASE + f"#/load/{LID}"); wait_load_page(o)
    check("3.10: the load's own Updates and history is labelled the same way", lambda: truthy(o.locator("#histCard .tl").count() > 0 and all(x.startswith("AP39TB5678 · ") for x in o.locator("#histCard .tl .where").all_inner_texts()), o.locator("#histCard .tl .where").all_inner_texts()[:4]))
    o.goto(BASE + "#/updates"); o.wait_for_selector("#upList .tl")
    # 3.7: search the updates by truck number or mill name
    check("3.7: a rate card shows its sawmill and size, not 'Load #null'", lambda: (expect(o.locator(".tl", has_text="Sawmill rate set").first).to_contain_text("Sawmill rates · Sawmill A"), expect(o.locator(".tl", has_text="Sawmill rate set").first).to_contain_text("Country Wood · Large · ₹365 per CFT"), expect(o.locator(".tl", has_text="Load #null")).to_have_count(0)))
    check("3.7: a wood-item rate says which sawmill and wood, the unit and the adjustment", lambda: expect(o.locator(".tl", has_text="purchase rate").first).to_contain_text("(Sawmill A · Country Wood): ₹350 per CFT · adjustment −₹500"))
    db("set session_replication_role = replica; insert into public.loads (load_no, load_date, vehicle_no, truck_stage) values ('L-0900', '2026-11-29', 'KA01ZZ9999', 'planning'); set session_replication_role = origin")   # another truck, made directly
    db("insert into public.load_costs (load_id, cost_type, amount) select id, 'Truck Freight', 5000 from public.loads where vehicle_no='KA01ZZ9999'")
    db("insert into public.sawmill_rates (sawmill_id, wood_type, size_grade, unit, rate, effective_from) select id, 'Acacia', 'medium', 'CFT', 410, '2026-11-25' from public.sawmills where name='Sawmill B'")
    o.goto(BASE + "#/loads"); o.reload(); o.wait_for_selector(".loadc"); o.goto(BASE + "#/updates"); o.wait_for_selector("#upSearch"); o.wait_for_selector(".tl")
    total = o.locator("#upList .tl").count()
    o.fill("#upSearch", "ap 39 tb 5678"); o.wait_for_selector("#upInfo:has-text('for')", timeout=8000); o.wait_for_timeout(300)
    heads = o.locator("#upList .tl .where").all_inner_texts()
    check("3.7: searching a truck number (spaces ignored) lists only that truck's updates", lambda: truthy(heads and all("AP39TB5678" in h for h in heads) and len(heads) < total, (heads, total)))
    check("3.7: the truck search includes its freight, rates and the staff update", lambda: (expect(o.locator("#upList .tl", has_text="Truck Freight").first).to_be_visible(), expect(o.locator("#upList .tl", has_text="Tarpaulin tied")).to_be_visible()))
    shot(o, "52_updates_search_truck")
    o.fill("#upSearch", "sawmill b"); o.wait_for_function("document.querySelector('#upInfo').textContent.includes('sawmill b')", timeout=8000); o.wait_for_timeout(300)
    check("3.7: searching a mill name shows that mill's rate card", lambda: expect(o.locator("#upList .tl", has_text="Sawmill rates · Sawmill B")).to_contain_text("Acacia · Medium · ₹410 per CFT"))
    check("3.7: ...and the freight of loads that went to that mill, but not other mills' rate cards or item rates", lambda: (expect(o.locator("#upList .tl", has_text="Truck Freight").first).to_be_visible(), expect(o.locator("#upList .tl", has_text="Sawmill rates · Sawmill A")).to_have_count(0), expect(o.locator("#upList .tl", has_text="(Sawmill A")).to_have_count(0), expect(o.locator("#upList .tl", has_text="KA01ZZ9999")).to_have_count(0)))
    shot(o, "53_updates_search_mill")
    o.fill("#upSearch", "nothing like this"); o.wait_for_selector("#upList:has-text('No truck or mill matches')", timeout=8000)
    check("3.7: a search that matches nothing says so", lambda: expect(o.locator("#upList")).to_contain_text('No truck or mill matches "nothing like this"'))
    o.fill("#upSearch", ""); o.wait_for_function(f"document.querySelectorAll('#upList .tl').length >= {total}", timeout=8000)
    check("3.7: clearing the search shows all updates again", lambda: truthy(o.locator("#upList .tl").count() >= total))
    o.goto(BASE + "#/updates"); o.wait_for_selector("#upList .tl")
    o.locator("#upList .tl", has_text="Sawmill rates · Sawmill B").click(); o.wait_for_selector("#rMill"); o.wait_for_timeout(500)
    check("3.7: tapping a rate card opens the rates page at that sawmill", lambda: truthy(o.locator("#rMill option:checked").inner_text().startswith("Sawmill B"), o.locator("#rMill option:checked").inner_text()))
    # 3.9: search boxes on Home and in each load's "Updates and history" lead to the Updates search
    o.goto(BASE + "#/"); o.wait_for_selector("#homeSearch")
    o.fill("#homeSearch input", "sawmill b"); o.press("#homeSearch input", "Enter"); o.wait_for_url("**#/updates", timeout=8000)
    o.wait_for_function("document.querySelector('#upInfo') && document.querySelector('#upInfo').textContent.includes('sawmill b')", timeout=8000)
    check("3.9: the search box on Home opens Updates with the results", lambda: (expect(o.locator("#upSearch")).to_have_value("sawmill b"), expect(o.locator("#upList .tl", has_text="Sawmill rates · Sawmill B")).to_be_visible()))
    o.goto(BASE + f"#/load/{LID}"); wait_load_page(o)
    check("3.9: a load's 'Updates and history' has the search box", lambda: expect(o.locator("#histCard #loadSearch input")).to_have_attribute("placeholder", "Truck number or mill name"))
    o.locator("#histCard").scroll_into_view_if_needed(); shot(o, "54_history_search", False)
    o.fill("#loadSearch input", "ap39tb5678"); o.click("#loadSearch button"); o.wait_for_url("**#/updates", timeout=8000)
    o.wait_for_function("document.querySelector('#upInfo') && document.querySelector('#upInfo').textContent.includes('ap39tb5678')", timeout=8000)
    check("3.9: ...and it searches all updates (here: this truck's)", lambda: truthy(o.locator("#upList .tl").count() > 0 and all("AP39TB5678" in h for h in o.locator("#upList .tl .where").all_inner_texts())))
    o.fill("#upSearch", ""); o.wait_for_timeout(500)
    s.goto(BASE + "#/"); s.wait_for_timeout(600)
    check("3.9: staff get no update search (they see no updates)", lambda: (expect(s.locator("#homeSearch")).to_have_count(0), expect(s.locator("#loadSearch")).to_have_count(0)))
    # 3.8: deleting a load also removes its photos from the file storage
    xid = db("select id from public.loads where vehicle_no='KA01ZZ9999'")[0][0]
    o.goto(BASE + f"#/load/{xid}"); wait_load_page(o)
    o.set_input_files("#fPick", SLIP_IMG); o.wait_for_selector(".card:has(h3:has-text('Other photos')) .file", timeout=10000)
    xpath = db("select storage_path from public.load_files where load_id=%s", (xid,))[0][0]
    stored = lambda: json.loads(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/__test/files").read())
    check("3.8: (before) the photo is in the file storage", lambda: truthy(("lorry-files/" + xpath) in stored(), xpath))
    o.click("#delLoad"); o.wait_for_url("**#/loads", timeout=8000); o.wait_for_timeout(500)
    check("3.8: deleting the load removes it and its photo from the file storage", lambda: truthy(db("select count(*) from public.loads where id=%s", (xid,))[0][0] == 0 and ("lorry-files/" + xpath) not in stored(), stored()))
    o.goto(BASE + "#/loads"); o.reload(); o.wait_for_selector(".loadc"); o.wait_for_timeout(600)
    check("T10 owner's list shows the truck flagged as changed", lambda: expect(o.locator(".loadc.edited", has_text="AP39TB5678")).to_be_visible())
    shot(o, "50_owner_home", True)

    # ============================================================ 3.15: attendance and daily updates (owner's answers 3 Dec, decisions 4 Dec)
    TODAY = db("select public.v2_today()::text")[0][0]
    STAFF1 = db("select id::text from public.profiles where full_name='Staff 1'")[0][0]
    s.goto(BASE + "#/"); s.reload(); s.wait_for_selector("#attCard .banner", timeout=8000)
    check("3.15: staff home asks for today's attendance (grey, not blocking)", lambda: (expect(s.locator("#attCard")).to_contain_text("Attendance not marked yet"), expect(s.locator("main a.btn", has_text="+ Add Truck")).to_be_visible()))
    check("3.15.1: staff and the accountant have 'My day' in the menu bar; the owner has 'Attendance' there", lambda: (expect(s.locator("#navDay")).to_have_text("My day"), expect(a.locator("#navDay")).to_have_text("My day"),
        expect(o.locator("#navDay")).to_have_text("Attendance"), truthy(o.locator("#navDay").get_attribute("href") == "#/attendance")))
    s.click("#navDay"); s.wait_for_selector("[data-mark=present]")
    check("3.15: My day offers Present, Half day and Absent", lambda: truthy(s.locator("[data-mark]").all_inner_texts() == ["Present", "Half day", "Absent"]))
    s.click("[data-mark=present]"); s.wait_for_selector("[data-mark=present][aria-pressed=true]", timeout=8000)
    check("3.15: Present is saved for today, with the time", lambda: truthy(db("select mark, overtime from public.attendance where person_id=%s and day=%s", (STAFF1, TODAY)) == [("present", False)]))
    s.click("#addVisit"); s.wait_for_selector("#sf_place")
    check("3.15: Add place offers the saved mills", lambda: truthy(s.locator("#dl_place option, datalist option").count() >= 3 or s.evaluate("(document.getElementById('sf_place').list || {options: []}).options.length") >= 3))
    sheet(s, {"place": "sawmill b", "work": "Checked 300 CFT teak; loading tomorrow"}); s.wait_for_selector("text=Checked 300 CFT teak", timeout=8000)
    check("3.15: the place is saved, linked to the saved mill, with what was done", lambda: truthy(db("select v.place, m.name, v.work from public.day_visits v left join public.sawmills m on m.id=v.sawmill_id where v.person_id=%s", (STAFF1,)) == [("Sawmill B", "Sawmill B", "Checked 300 CFT teak; loading tomorrow")]))
    s.click("#addVisit"); sheet(s, {"place": "Rajahmundry market", "work": "Asked acacia prices"}); s.wait_for_selector("text=Asked acacia prices", timeout=8000)
    s.fill("#dayNote", "Two mills ready for Monday"); s.click("#saveNote"); s.wait_for_timeout(700)
    check("3.15: the day-end note is saved", lambda: truthy(db("select day_note from public.attendance where person_id=%s and day=%s", (STAFF1, TODAY)) == [("Two mills ready for Monday",)]))
    s.click("[data-mark=half]"); s.wait_for_selector("[data-mark=half][aria-pressed=true]", timeout=8000)
    check("3.15: staff can change today's mark (Half day), and the change is kept in history", lambda: truthy(db("select mark from public.attendance where person_id=%s and day=%s", (STAFF1, TODAY)) == [("half",)]
        and db("select old_row->>'mark', new_row->>'mark' from public.attendance_history where person_id=%s and entity='attendance' and action='update' and old_row->>'mark' is distinct from new_row->>'mark'", (STAFF1,)) == [("present", "half")]))
    check("3.15: My week shows today as ½ (yellow)", lambda: expect(s.locator(f".wkd[data-day='{TODAY}'] .am.am-half")).to_have_text("½"))
    shot(s, "60_staff_my_day", True)
    probe = pr.evaluate("""async (d) => { const y = new Date(Date.parse(d + 'T00:00:00Z') - 864e5).toISOString().slice(0, 10);
      const sb = window.supabase.createClient(location.origin, 'local-anon-key', {auth:{storageKey:'probe3'}});
      await sb.auth.signInWithPassword({email:'9848000001@staff.adityatraders.in', password:'staff-test-pass-1'});
      const me = (await sb.auth.getUser()).data.user.id;
      const r1 = await sb.from('attendance').insert({person_id: me, day: y, mark: 'present'});
      const r2 = await sb.from('attendance').select('person_id'); const r3 = await sb.from('attendance_history').select('*');
      const r4 = await sb.from('attendance').update({overtime: true}).eq('person_id', me).eq('day', d);
      return {past: r1.error ? r1.error.message : 'saved', ids: [...new Set((r2.data || []).map(x => x.person_id))], hist: (r3.data || []).length, ot: r4.error ? r4.error.message : 'saved'}; }""", TODAY)
    check("3.15: through the API, staff cannot fill an earlier day, see others or the history, or mark overtime", lambda: truthy("only fill in today" in probe["past"] and probe["ids"] == [STAFF1] and probe["hist"] == 0 and "Only the owner marks overtime" in probe["ot"], probe))
    # owner: everyone's week
    o.goto(BASE + "#/"); o.reload(); o.wait_for_selector("#attCard .banner", timeout=8000)
    check("3.15: the owner's home shows today's attendance", lambda: (expect(o.locator("#attCard")).to_contain_text("Attendance today"), expect(o.locator("#attCard")).to_contain_text("1 half day"), expect(o.locator("#attCard")).to_contain_text("10 not marked")))
    o.click("#navDay"); o.wait_for_selector("table.attg")
    check("3.15.1: the owner's Attendance button opens everyone's week and is highlighted", lambda: truthy(o.locator("#navDay").get_attribute("aria-current") == "page"))
    ravi = o.locator("table.attg tbody tr", has=o.locator(f"a[href='#/attendance/{STAFF1}']"))
    check("3.15: the owner's week grid has everyone except the owner, Staff 1 half day today with 2 places", lambda: (truthy(o.locator("table.attg tbody tr").count() == 11, o.locator("table.attg tbody tr").count()),
        expect(o.locator(f"[data-cell='{STAFF1}|{TODAY}']")).to_have_text("½"), expect(ravi).to_contain_text("2 pl."), expect(o.locator(".att-today")).to_contain_text("Not marked")))
    tomorrow = db("select (public.v2_today() + 1)::text")[0][0]
    o.click("#addHol"); sheet(o, {"day": tomorrow, "name": "Sankranti"}); o.wait_for_selector("text=Sankranti", timeout=8000)
    check("3.15: the owner marks a holiday; staff see it too", lambda: truthy(db("select name from public.holidays where day=%s", (tomorrow,)) == [("Sankranti",)]))
    o.locator(f"[data-cell='{STAFF1}|{TODAY}']").click(); o.wait_for_selector(".sheet")
    check("3.15: tapping a day shows its places and day-end note", lambda: (expect(o.locator(".sheet")).to_contain_text("Sawmill B"), expect(o.locator(".sheet")).to_contain_text("Two mills ready for Monday")))
    o.click("#sheetOk"); o.wait_for_selector("[data-seg=mark]")
    o.click(".sheet [data-seg=mark][data-v=present]"); o.check("#sf_overtime"); o.fill("#sf_note", "Stayed for night loading"); o.click("#sheetOk"); o.wait_for_timeout(900)
    check("3.15: the owner corrects the day: Present with overtime", lambda: (truthy(db("select mark, overtime, note from public.attendance where person_id=%s and day=%s", (STAFF1, TODAY)) == [("present", True, "Stayed for night loading")]),
        expect(o.locator(f"[data-cell='{STAFF1}|{TODAY}'] sup.ot")).to_have_text("OT")))
    shot(o, "61_owner_attendance_week", True)
    with o.expect_download(timeout=20000) as dl3:
        o.click("#awXlsx")
    xp = os.path.join(SHOTS, "attendance_week.xlsx"); dl3.value.save_as(xp); wb = openpyxl.load_workbook(xp, data_only=True)
    att_rows = [[c.value for c in r] for r in wb["Attendance"].iter_rows()]
    check("3.15: the week downloads as Excel: attendance, places and notes", lambda: truthy(wb.sheetnames == ["Attendance", "Places", "Notes"] and any(r[0] == "Staff 1" and "Present + overtime" in r for r in att_rows)
        and len(xl_table(wb["Places"])[1]) == 2, (wb.sheetnames, att_rows[:2])))
    o.locator(f"table.attg a[href='#/attendance/{STAFF1}']").click(); o.wait_for_selector("#editTarget")
    o.click("#editTarget"); sheet(o, {"target": "Visit 5 mills; 3 trucks loaded"}); o.wait_for_selector("text=Visit 5 mills; 3 trucks loaded", timeout=8000)
    check("3.15: the owner sets Staff 1's target for the week", lambda: truthy(db("select target from public.weekly_targets where person_id=%s", (STAFF1,)) == [("Visit 5 mills; 3 trucks loaded",)]))
    check("3.15: the person's week lists each change with who made it", lambda: (expect(o.locator(".card", has_text="Changes this week")).to_contain_text("Half day → Present + overtime, note"), expect(o.locator(".card", has_text="Changes this week")).to_contain_text("Owner"), expect(o.locator(".card", has_text="Changes this week")).to_contain_text("day-end note")))
    shot(o, "62_owner_person_week", True)
    s.goto(BASE + "#/day"); s.reload(); s.wait_for_selector("[data-mark]")
    check("3.15: staff see their target and the owner's overtime", lambda: (expect(s.locator("main")).to_contain_text("Visit 5 mills; 3 trucks loaded"), expect(s.locator("main")).to_contain_text("Overtime")))
    a.goto(BASE + "#/day"); a.wait_for_selector("[data-mark]")
    check("3.15: the accountant marks their own day too, and sees nobody else's", lambda: (truthy(a.locator("table.attg").count() == 0), expect(a.locator("main")).not_to_contain_text("Staff 1")))
    a.goto(BASE + "#/attendance"); a.wait_for_timeout(600)
    check("3.15: only the owner opens everyone's attendance (others are sent to My day)", lambda: truthy(a.url.endswith("#/day"), a.url))

    # ============================================================ 3.16 / 3.18: the Mills App (own mills, vehicles, the day book, expenses)
    o.goto(BASE + "#/"); o.wait_for_selector(".appsw")
    check("3.16: owner home has the Loads | Mill switch", lambda: truthy(o.locator(".appsw button").all_inner_texts() == ["Loads", "Mill"]))
    o.click("[data-app=mill]"); o.wait_for_selector("[data-addmill]")
    check("3.18: the Mills App has its own menu bar (Home, Attendance, Vehicles, Expenses, More) and starts with Our mills: + Add New Mill", lambda: (
        truthy([x for x in o.locator("#nav a:visible").all_inner_texts()] == ["Home", "Attendance", "Vehicles", "Expenses", "More"], o.locator("#nav a:visible").all_inner_texts()), expect(o.locator("#navLoads")).to_be_hidden(),
        expect(o.locator("main")).to_contain_text("No mills yet")))
    o.click("[data-addmill]"); sheet(o, {"name": "RBM Mill", "place": "Rajanagaram"}); o.wait_for_selector(".millcard")
    RBM = db("select id from public.mill_units where name='RBM Mill'")[0][0]
    o.goto(BASE + "#/team"); o.wait_for_selector("#addPerson")
    add_person("Mill staff", "Kittu", "9848012345", "mill-test-pass-1", {"perm_mill_att": True})
    add_person("Mill staff", "Raju", "9848012346", "mill-test-pass-2", {"perm_mill_att": False})
    mp = {r[0]: r[1:] for r in db("select full_name, role, perm_mill, perm_mill_att, perm_finance, mill_unit_id from public.profiles where full_name in ('Kittu','Raju')")}
    check("3.18: the owner adds Mill staff logins tied to RBM Mill: Kittu (supervisor, attendance) and Raju (mill entries)", lambda: truthy(mp == {"Kittu": ("mill", True, True, False, RBM), "Raju": ("mill", True, False, False, RBM)}, mp))
    KITTU, RAJU = [db("select id::text from public.profiles where full_name=%s", (n,))[0][0] for n in ("Kittu", "Raju")]
    o.goto(BASE + "#/m/veh"); o.wait_for_selector("#addVeh")
    o.click("#addVeh"); sheet(o, {"vehicle_no": "ap 39 tv 1234", "kind": "van", "keeper_id": "Raju · Mill staff"}); o.wait_for_selector("text=AP39TV1234")
    o.click("#addVeh"); sheet(o, {"vehicle_no": "AP05TU7777", "kind": "lorry", "status": "repair"}); o.wait_for_selector("text=AP05TU7777")
    check("3.16: vehicles added (number stored in capitals, without spaces), with who updates each", lambda: truthy(db("select vehicle_no, kind, status, keeper_id::text from public.vehicles order by id") == [("AP39TV1234", "van", "running", RAJU), ("AP05TU7777", "lorry", "repair", None)]))
    VAN = db("select id from public.vehicles where vehicle_no='AP39TV1234'")[0][0]
    o.goto(BASE + "#/m"); o.wait_for_selector(f"[data-fuel='{VAN}']")
    o.click(f"[data-fuel='{VAN}']"); sheet(o, {"qty": "20", "qty_unit": "L", "amount": "2000"}); o.wait_for_timeout(700)
    check("3.16: the owner enters the van's fuel", lambda: truthy(db("select kind, item, amount::int, vehicle_id from public.mill_expenses") == [("fuel", "Diesel", 2000, VAN)]))
    o.click("#addExp"); sheet(o, {"kind": "Mill expense", "item": "Rope", "qty": "1", "qty_unit": "pcs", "amount": "100"}); o.wait_for_timeout(700)
    shot(o, "70_owner_mill_home", True)

    k = phone("kittu"); k.goto(BASE); k.click("[data-pick='mill']"); k.fill("#lUser", "98480 12345"); k.fill("#lPw", "mill-test-pass-1"); k.click("#lBtn"); k.wait_for_selector(".mcal", timeout=10000)
    check("3.18: a Mill staff login opens straight on its mill's month: no Loads, no switch, no My day", lambda: (truthy(k.url.endswith(f"#/m/u/{RBM}"), k.url), expect(k.locator(".appsw")).to_have_count(0),
        truthy(k.locator("#nav a:visible").all_inner_texts() == ["Home", "Today", "Week", "Suppliers", "More"], k.locator("#nav a:visible").all_inner_texts())))
    k.click(".bigday"); k.wait_for_selector("#addWorker")
    k.click("#addWorker"); sheet(k, {"name": "Ramu", "work": "Sawyer"}); k.wait_for_selector("text=Ramu")
    k.click("#addWorker"); sheet(k, {"name": "Lakshmi"}); k.wait_for_selector("text=Lakshmi")
    RAMU, LAKSHMI = [db("select id from public.mill_workers where name=%s", (n,))[0][0] for n in ("Ramu", "Lakshmi")]
    k.click(f"[data-wm='{RAMU}|present']"); k.wait_for_selector(f"[data-wm='{RAMU}|present'][aria-pressed=true]")
    k.click(f"[data-wm='{LAKSHMI}|half']"); k.wait_for_selector(f"[data-wm='{LAKSHMI}|half'][aria-pressed=true]")
    k.click(f"[data-wmore='{RAMU}']"); sheet(k, {"overtime": True}); k.wait_for_selector(".steppane .pill.ot")
    check("3.16: the supervisor marks the sheet with one tap each (P, ½), and OT on a name", lambda: truthy(db("select w.name, a.mark, a.overtime, a.created_by::text from public.mill_attendance a join public.mill_workers w on w.id=a.worker_id order by w.name") ==
        [("Lakshmi", "half", False, KITTU), ("Ramu", "present", True, KITTU)]))
    shot(k, "71_supervisor_day_book", True)
    k.goto(BASE + "#/m/att"); k.wait_for_selector("table.attg")
    YDAY = db("select (public.v2_today() - 1)::text")[0][0]
    if db("select extract(dow from public.v2_today())::int")[0][0] == 0: k.click("#msPrev"); k.wait_for_selector(f"[data-wcell='{LAKSHMI}|{YDAY}']")   # on a Sunday, yesterday is last week
    k.locator(f"[data-wcell='{LAKSHMI}|{YDAY}']").click(); sheet(k, {"mark": "absent"}); k.wait_for_timeout(500)
    check("3.19: the supervisor's week sheet; an earlier day that is not saved can still be marked", lambda: (truthy(k.locator("table.attg tbody tr").count() == 2),
        truthy(db("select count(*) from public.mill_attendance where day=%s", (YDAY,))[0][0] == 1)))
    shot(k, "72_supervisor_sheet_week", True)
    k.goto(BASE + "#/loads"); k.wait_for_timeout(900)
    check("3.16: Mill staff opening a Loads screen are sent to the Mills App", lambda: truthy("#/m" in k.url, k.url))

    r = phone("raju"); r.goto(BASE); r.click("[data-pick='mill']"); r.fill("#lUser", "98480 12346"); r.fill("#lPw", "mill-test-pass-2"); r.click("#lBtn"); r.wait_for_selector(".mcal", timeout=10000)
    check("3.18: the van keeper (Mill entries, no attendance) has his mill, his van and his expenses", lambda: (expect(r.locator(".qa a", has_text="My vehicle")).to_be_visible(), expect(r.locator("#navMAtt")).to_be_hidden(),
        truthy(r.locator("#nav a:visible").all_inner_texts() == ["Home", "Today", "Suppliers", "Vehicles", "Expenses", "More"], r.locator("#nav a:visible").all_inner_texts())))
    r.goto(BASE + f"#/m/veh/{VAN}"); r.wait_for_selector("#vTrip")
    check("3.16: the keeper sees only his van", lambda: truthy(r.locator("text=AP05TU7777").count() == 0))
    r.click("#vTrip"); sheet(r, {"to_place": "Rajahmundry", "purpose": "Planks to a buyer", "km_start": "10500", "km_end": "10562"}); r.wait_for_timeout(700)
    r.click("#vMoney"); sheet(r, {"amount": "500"}); r.wait_for_timeout(700)
    check("3.16: the keeper adds today's trip (from the mill) and money given to the driver", lambda: (truthy(db("select from_place, to_place, km_end - km_start, created_by::text from public.vehicle_runs") == [("RBM Mill", "Rajahmundry", 62, RAJU)]),
        truthy(db("select kind, item, amount::int, created_by::text from public.mill_expenses where vehicle_id=%s and kind='driver'", (VAN,)) == [("driver", "Given to driver", 500, RAJU)])))
    r.goto(BASE + "#/m/exp"); r.wait_for_selector(".tile")
    check("3.16: the keeper sees only his own expense entries (not the owner's fuel or rope)", lambda: (expect(r.locator("main")).to_contain_text("Given to driver"), expect(r.locator("main")).not_to_contain_text("Rope"), expect(r.locator("main")).not_to_contain_text("2,000")))
    r.goto(BASE + f"#/m/veh/{VAN}"); r.wait_for_selector("#vTrip")
    shot(r, "73_keeper_van_week", True)

    o.goto(BASE + "#/m/sum"); o.wait_for_selector("#sumXlsx")
    check("3.16: owner's Mill summary: spent this week, by kind and by vehicle, and workers' leaves, half days and OT", lambda: (expect(o.locator(".tile").first).to_contain_text("₹2,600"),
        expect(o.locator("table", has_text="AP39TV1234")).to_contain_text("₹500"), expect(o.locator(".card", has_text="Mill workers")).to_contain_text("Lakshmi"), expect(o.locator(".card", has_text="Mill workers")).to_contain_text("Half day")))
    shot(o, "74_owner_mill_summary", True)
    with o.expect_download(timeout=20000) as dl4:
        o.click("#sumXlsx")
    sp = os.path.join(SHOTS, "mill_summary.xlsx"); dl4.value.save_as(sp); swb = openpyxl.load_workbook(sp, data_only=True)
    check("3.16: the summary downloads as Excel (summary, expenses, trips, mill attendance)", lambda: truthy(swb.sheetnames == ["Summary", "Expenses", "Trips", "Mill attendance"] and len(xl_table(swb["Expenses"])[1]) == 3, swb.sheetnames))
    o.goto(BASE + "#/updates"); o.wait_for_selector("#attSum .card")
    check("3.16: the owner's Updates show the week's attendance exceptions only (staff and mill workers): leaves, half days, OT", lambda: (expect(o.locator("#attSum")).to_contain_text("Staff 1"), expect(o.locator("#attSum")).to_contain_text("Lakshmi · mill"),
        expect(o.locator("#attSum")).to_contain_text("Ramu · mill"), expect(o.locator("#navLoads")).to_be_visible()))
    shot(o, "75_owner_updates_attendance", False)

    a.goto(BASE + "#/"); a.wait_for_selector(".appsw"); a.click("[data-app=mill]"); a.wait_for_selector("#addExp")
    check("3.16: the accountant has the Mill side for money (vehicles, expenses, summary) but not the attendance sheet", lambda: (expect(a.locator("#navMAtt")).to_be_hidden(), expect(a.locator("#millAtt")).to_have_count(0), expect(a.locator("#navMVeh")).to_be_visible()))
    a.click("#addExp"); sheet(a, {"kind": "Monthly expense", "day": YDAY, "item": "Power bill", "amount": "5400"}); a.wait_for_timeout(700)
    check("3.16: the accountant enters a monthly expense for an earlier date", lambda: truthy(db("select kind, day::text, amount::int from public.mill_expenses where item='Power bill'") == [("monthly", YDAY, 5400)]))
    a.goto(BASE + "#/m/sum"); a.wait_for_selector("#sumXlsx")
    check("3.16: the accountant's summary has no workers' attendance", lambda: expect(a.locator(".card", has_text="Mill workers")).to_have_count(0))
    s.goto(BASE + "#/"); s.wait_for_selector("main a.btn"); s.goto(BASE + "#/m"); s.wait_for_timeout(600)
    check("3.16: loads staff without Mill permissions have no switch and no Mill side", lambda: (expect(s.locator(".appsw")).to_have_count(0), truthy(s.url.endswith("#/"), s.url)))

    # ============================================================ 3.16.1: staff only look at a truck that has left or a cancelled load
    left = db("select id from public.loads where truck_stage in ('in_transit','delivered','completed') order by id limit 1")
    if left:
        s.goto(BASE + f"#/load/{left[0][0]}"); s.wait_for_selector("#stageCard", timeout=10000)
        check("3.16.1: staff on a truck that has left see no Add sawmill, Add wood item, Edit or Change stage", lambda: (expect(s.locator("#addAlloc")).to_have_count(0), expect(s.locator("[data-additem]")).to_have_count(0),
            expect(s.locator("[data-item]")).to_have_count(0), expect(s.locator("button[data-alloc]")).to_have_count(0), expect(s.locator("#setStage")).to_have_count(0)))
    cx = db("select id from public.loads where truck_stage = 'under_loading' order by id desc limit 1") or db("insert into public.loads (vehicle_no, truck_stage, capacity_t, driver_name) values ('AP39TV7777', 'under_loading', 30, 'Driver') returning id")
    if cx:
        db("set session_replication_role = replica; update public.loads set truck_stage='cancelled' where id=%s; set session_replication_role = origin" % int(cx[0][0]))
        s.goto(BASE + f"#/load/{cx[0][0]}"); s.wait_for_selector("#stageCard", timeout=10000)
        check("3.16.1: staff on a cancelled load: a note that the owner cancelled it, and nothing to change", lambda: (expect(s.locator(".banner", has_text="The owner cancelled this load")).to_be_visible(),
            expect(s.locator("#addAlloc")).to_have_count(0), expect(s.locator("#setStage")).to_have_count(0), expect(s.locator("#nextStep")).to_have_count(0)))
        o.goto(BASE + f"#/load/{cx[0][0]}"); o.wait_for_selector("#stageCard", timeout=10000)
        check("3.16.1: the owner can still change a cancelled load (Change stage)", lambda: expect(o.locator("#setStage")).to_be_visible())

    # ============================================================ 3.16.1: sign out always works, and only on this phone
    so = phone("signout"); scopes = []
    so.on("request", lambda r: scopes.append(r.url.split("scope=")[-1]) if "/auth/v1/logout" in r.url else None)
    login(so, *OWNER); so.goto(BASE + "#/more"); so.wait_for_selector("#signOut"); so.click("#signOut"); so.wait_for_selector(".appchoices", timeout=10000)
    check("3.16.1: Sign out goes back to the opening page (Loads App / Mills App), signing out only this phone (the owner login is shared by two phones)", lambda: (expect(so.locator("#nav")).to_be_hidden(), truthy(scopes == ["local"], scopes)))
    so.route("**/auth/v1/logout**", lambda r: r.fulfill(status=500, body='{"message":"server error"}', content_type="application/json"))
    login(so, *OWNER); so.goto(BASE + "#/m"); so.wait_for_timeout(600); so.goto(BASE + "#/more"); so.wait_for_selector("#signOut"); so.click("#signOut"); so.wait_for_selector(".appchoices", timeout=10000)
    so.reload(); so.wait_for_selector(".appchoices", timeout=10000)
    check("3.16.1: Sign out still works when the server cannot sign out (Mill side), and stays signed out after reopening", lambda: expect(so.locator(".appchoices")).to_be_visible())
    so.unroute("**/auth/v1/logout**"); so.route("**/auth/v1/logout**", lambda r: None)   # the server never answers
    login(so, *OWNER); so.goto(BASE + "#/more"); so.wait_for_selector("#signOut"); so.click("#signOut")
    check("3.16.1: the button shows it is working, and sign out finishes even if the server never answers", lambda: (expect(so.locator("#signOut")).to_have_text("Signing out…"), so.wait_for_selector(".appchoices", timeout=10000)))
    so.context.close()

    bad = [e for e in console_errors if "ERR_INTERNET_DISCONNECTED" not in e and "Failed to fetch" not in e]
    check("no JavaScript errors in any session", lambda: truthy(not bad, bad[:3]))
except Exception:
    traceback.print_exc(); ok("test run crashed", False)
finally:
    browser.close(); pw.stop(); srv.terminate()
print(f"\n{sum(results)} passed, {len(results) - sum(results)} failed")
sys.exit(0 if all(results) else 1)
