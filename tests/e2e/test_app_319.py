"""Browser tests for app 3.19: the mill book like the paper register, and each mill's profit or loss (6 Dec 2026).
Real app page + real supabase-js + local Supabase stand-in + the real schema (with 023) on local Postgres. Phone-sized screens.
- Mill staff fill an earlier day that is not saved (up to 7 days; owner setting); a saved day is locked; too far back: owner only.
- Steps on a holiday; NMR men/women × rate; production size + lengths × pieces, CFT optional; permit numbers; outgoing sale rate;
  expenditure with item and quantity; Tea.
- Week page like the register: tap boxes to mark, a day's name marks everyone present, group subtotals, NMR row, weekly abstract
  (the paper's week 29 Nov – 5 Dec: 12,050 + 10,050 + 3,950 + 3,410 + 500 = 29,960), PDF.
- Profit or loss (owner and accountant): sales, sorted costs with entries, Why, Check first, stock value, week and month;
  mill staff cannot open it or read stock values."""
import datetime as dt, json, os, re, subprocess, sys, time, traceback
import psycopg, openpyxl
from playwright.sync_api import sync_playwright, expect
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from config import DSN, SBJS, XLSX, JSPDF, AUTOT, CHROME, reset_db

ROOT = os.path.dirname(os.path.abspath(__file__))
PORT = 8766; BASE = f"http://127.0.0.1:{PORT}/app/"
SHOTS = os.path.join(ROOT, "shots_319"); os.makedirs(SHOTS, exist_ok=True)
# local test values only
USERS = {"owner": ("d0000000-0000-0000-0000-000000000001", "owner@adityatraders.test", "owner-test-pass", "owner", "Aditya"),
         "acc": ("d0000000-0000-0000-0000-000000000002", "acc@adityatraders.test", "acc-test-pass-1", "accountant", "Accountant"),
         "mani": ("d0000000-0000-0000-0000-000000000003", "9848000201@staff.adityatraders.in", "mill-test-pass-1", "mill", "Mani")}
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
for k, (uid, email, _, role, name) in USERS.items():
    db("insert into auth.users (instance_id,id,aud,role,email) values ('00000000-0000-0000-0000-000000000000',%s,'authenticated','authenticated',%s)", (uid, email))
    db("update public.profiles set full_name=%s, role=%s, active=true, perm_finance=%s where id=%s", (name, role, role == "accountant", uid))
A = db("insert into public.mill_units (name, place) values ('Sabbavaram Mill', 'Sabbavaram') returning id")[0][0]
db("update public.mill_units set created_at = now() - interval '40 days'")
# Mani with every box ticked, as on the first day: 022 keeps only the Mill boxes
db("update public.profiles set perm_mill=true, perm_mill_att=true, perm_finance=true, perm_plan=true, perm_rates=true, perm_people=true, mill_unit_id=%s where id=%s", (A, USERS["mani"][0]))
T = db("select public.v2_today()")[0][0]; TODAY = str(T)
D = lambda n: str(T - dt.timedelta(days=n))
WS = T - dt.timedelta(days=(T.weekday() + 1) % 7) - dt.timedelta(days=14)   # the paper's week = the week before last (Sunday)
WD = lambda i: str(WS + dt.timedelta(days=i))                                # 0 Sun … 6 Sat
# ---- the paper's week (29 Nov – 5 Dec), entered as last week: workers, wages, groups (test names from the register)
G1 = [("Madhava", 1000, ["P", "P", "", "", "P", "P"]), ("Paparao", 700, ["P", "P", "", "", "P", "P"]), ("Santhosh", 600, ["P", "P", "", "", "P", "P"]),
      ("Y. Paparao", 900, ["P", "P", "", "", "", ""]), ("Dhanalakshmi", 350, ["P", "P", "", "", "P", ""])]
G2 = [("Trinadh", 1000, ["P", "P", "", "", "H", "P"]), ("Achuth", 600, ["P", "P", "P", "", "", "P"]), ("Eswar", 600, ["P", "P", "P", "", "", ""]),
      ("Chanti", 600, ["P", "P", "", "", "P", ""]), ("Gowri", 350, ["", "P", "", "", "", ""])]
for grp, rows in [("Group 1", G1), ("Group 2", G2)]:
    for name, wage, marks in rows:
        wid = db("insert into public.mill_workers (unit_id, name, daily_wage, ot_amount, grp) values (%s, %s, %s, 200, %s) returning id", (A, name, wage, grp))[0][0]
        db("update public.mill_workers set created_at = now() - interval '30 days' where id=%s", (wid,))
        for i, m in enumerate(marks):
            if m: db("insert into public.mill_attendance (worker_id, day, mark, overtime) values (%s, %s, %s, %s)", (wid, WD(i + 1), {"P": "present", "H": "half"}[m], name == "Trinadh" and i == 5))
db("insert into public.mill_labour (unit_id, day, men, women, rate_men, rate_women, amount, work) values (%s, %s, 6, 0, 600, null, 3600, 'Loading'), (%s, %s, 0, 1, null, 350, 350, 'Cleaning')", (A, WD(3), A, WD(2)))
for i, item, qty, unit, amt in [(1, "Rope", 1, "Nos", 100), (2, "Diesel", 10, "L", 1000), (2, "Petrol", 3, "L", 360), (2, "Engine oil", 2, "L", 230),
                                (4, "Food", None, None, 200), (4, "Xerox", None, None, 20), (4, "Labour food", None, None, 700), (5, "Waste oil", 20, "L", 800)]:
    db("insert into public.mill_cash (unit_id, day, direction, amount, category, item, qty, qty_unit) values (%s, %s, 'out', %s, 'Expense', %s, %s, %s)", (A, WD(i), amt, item, qty, unit))
db("insert into public.mill_cash (unit_id, day, direction, amount, category, description) values (%s, %s, 'out', 500, 'Tea', 'Tea for the week')", (A, WD(6)))
db("insert into public.mill_incoming (unit_id, day, vehicle_no, from_name, wood, qty, qty_unit, rate) values (%s, %s, 'AP39QR9862', 'Tonam', 'Mango', 5380, 'Kg', 6.5), (%s, %s, 'AP39TM6924', 'Tonam', 'Mango', 5240, 'Kg', null)", (A, WD(0), A, WD(4)))
db("""insert into public.mill_outgoing (unit_id, day, vehicle_no, item, qty, qty_unit, rate, amount_received) values
  (%s, %s, 'OD10AD2208', 'Palaks', 148.304, 'CFT', 1200, 0), (%s, %s, 'OD10AD9978', '3x2 and 4x3', 107.2076, 'CFT', 1200, 0),
  (%s, %s, 'AP31TN2349', 'Firewood', 18, 'Tons', null, 9000), (%s, %s, 'AP39UW8326', 'Bottu', 2040, 'Kg', null, 0)""", (A, WD(2), A, WD(3), A, WD(3), A, WD(4)))
db("insert into public.mill_days (unit_id, day, holiday) values (%s, %s, true)", (A, WD(4)))   # Thursday: "off"
json.dump({u[1]: [u[0], u[2]] for u in USERS.values()}, open("/tmp/e2e_users_319.json", "w"))
subprocess.run(f"pkill -f 'fake_supabase.py {PORT}'", shell=True)
srv = subprocess.Popen([sys.executable, os.path.join(ROOT, "fake_supabase.py"), str(PORT)], env={**os.environ, "FAKE_SB_USERS": "/tmp/e2e_users_319.json"})
time.sleep(1.2)
pw = sync_playwright().start()
browser = pw.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])


def cdn(route):
    u = route.request.url
    path = SBJS if "jsdelivr" in u else JSPDF if "jspdf.umd" in u else AUTOT if "autotable" in u else XLSX
    route.fulfill(path=path, content_type="text/javascript")


def phone(tag, w=390, h=844):
    ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=2, accept_downloads=True)
    pg = ctx.new_page()
    pg.route("https://cdn.jsdelivr.net/**", cdn); pg.route("https://cdnjs.cloudflare.com/**", cdn)
    pg.route("https://fonts.googleapis.com/**", lambda r: r.fulfill(body="", content_type="text/css"))
    pg.on("dialog", lambda d: d.accept())
    pg.on("pageerror", lambda e: console_errors.append(f"{tag}: {e}"))
    pg.on("console", lambda m: console_errors.append(f"{tag}: {m.text}") if m.type == "error" and "406" not in m.text and "Failed to load resource" not in m.text else None)
    return pg


def login(pg, who, app="loads", password=None, expect_nav=True):
    pg.goto(BASE); pg.click(f"[data-pick='{app}']")
    user = USERS[who][1]; user = user.split("@staff")[0] if "@staff" in user else user
    pg.fill("#lUser", user); pg.fill("#lPw", password or USERS[who][2]); pg.click("#lBtn")
    if expect_nav: pg.wait_for_selector("#nav:not(.hidden)", timeout=10000); pg.wait_for_timeout(400)


def sheet(pg, values, ok_btn=True):
    sh = pg.wait_for_selector(".sheet")
    for k, v in values.items():
        el = pg.locator("#sf_" + k)
        t = el.evaluate("e => e.tagName + ':' + (e.type || '')")
        if t.startswith("SELECT"):
            el.select_option(value=str(v)[1:]) if str(v).startswith("=") else el.select_option(label=v)
        elif t.endswith("checkbox"): el.set_checked(bool(v))
        elif t.endswith("hidden"): pg.click(f".sheet [data-seg='{k}'][data-v='{v}']")
        else: el.fill(str(v))
    if ok_btn:
        pg.click("#sheetOk")
        try: sh.wait_for_element_state("hidden", timeout=8000)
        except Exception:
            print("SHEET STUCK:", pg.locator(".sheet h2").all_inner_texts(), pg.locator("#sheetErr").all_inner_texts(), pg.locator(".toast").all_inner_texts()); raise
        pg.wait_for_timeout(500)


def shot(pg, name, full=True):
    pg.screenshot(path=os.path.join(SHOTS, name + ".png"), full_page=full)


def api(pg, who, password, js):
    """Run js (an async function body using `sb`) with a separate client signed in as `who`, like a second device."""
    return pg.evaluate("""async ([email, pw, body]) => {
      const sb = window.supabase.createClient(location.origin, 'local-anon-key', {auth:{storageKey:'probe' + Math.random()}});
      await sb.auth.signInWithPassword({email, password: pw});
      return await (new Function('sb', 'return (async () => {' + body + '})()'))(sb); }""", [USERS[who][1], password, js])


def toast(pg):
    try: return pg.locator(".toast").inner_text(timeout=3000)
    except Exception: return ""


try:
    # ============================================================ Mani: earlier days are open until saved
    m = phone("mani"); login(m, "mani", "mill"); m.wait_for_selector(".mcal", timeout=10000)
    check("the mill home lists the days not saved yet, as buttons to fill", lambda: (expect(m.locator(".banner.amber").first).to_contain_text("Not saved yet"), truthy(m.locator(".banner.amber a.btn").count() >= 3)))
    check("Mani does not get Profit or loss (Mill staff)", lambda: truthy(m.locator(".qa a", has_text="Profit or loss").count() == 0))
    shot(m, "01_mill_home_not_saved")
    Y = D(1)
    m.goto(BASE + f"#/m/u/{A}/d/{Y}"); m.wait_for_selector(".steps")
    check("yesterday: 'Filling an earlier day', the parts have add buttons", lambda: (expect(m.locator(".banner.amber").first).to_contain_text("Filling an earlier day"), expect(m.locator("#addWorker")).to_be_visible()))
    # attendance: mark everybody (P) on the day page
    for b in m.locator("[data-wm$='|present']").all():
        b.click(); m.wait_for_timeout(350)
    m.wait_for_timeout(600)
    ok("all ten workers marked for yesterday", db("select count(*) from public.mill_attendance where day=%s", (Y,))[0][0] == 10)
    m.click("#addLab"); sheet(m, {"men": 6, "rate_men": 600, "women": 1, "rate_women": 350, "work": "Loading"})
    ok("NMR saved: 6 × 600 + 1 × 350 = 3,950, and paid from the cash", db("select men, women, amount from public.mill_labour where day=%s", (Y,)) == [(6, 1, 3950)]
       and db("select amount from public.mill_cash where day=%s and category='Outside labour'", (Y,)) == [(3950,)])
    check("the day shows 'Men 6 × ₹600 · Women 1 × ₹350'", lambda: expect(m.locator(".steppane")).to_contain_text("6 men × ₹600 · 1 woman × ₹350"))
    m.click("[data-step='prod']"); m.wait_for_selector("#addProd"); m.click("#addProd")
    m.wait_for_selector(".sheet"); m.fill("#sf_item", "Palaks"); m.fill("#sf_size", "2×2")
    rows = m.locator("#sf_lengths_rows .drow")
    rows.nth(0).locator(".dd").fill("6 ft"); rows.nth(0).locator(".dp").fill("70")
    m.click("#sf_lengths_add"); m.locator("#sf_lengths_rows .drow").nth(1).locator(".dd").fill("7 ft"); m.locator("#sf_lengths_rows .drow").nth(1).locator(".dp").fill("67")
    m.click("#sf_lengths_add"); m.locator("#sf_lengths_rows .drow").nth(2).locator(".dd").fill("8 ft"); m.locator("#sf_lengths_rows .drow").nth(2).locator(".dp").fill("60")
    m.fill("#sf_qty", "38.806"); m.click("#sheetOk"); m.wait_for_timeout(900)
    p = db("select item, size, lengths, qty from public.mill_production where day=%s", (Y,))
    ok("production as on the paper: Palaks 2×2, 6 ft 70 / 7 ft 67 / 8 ft 60, CFT typed 38.806", p and p[0][0] == "Palaks" and p[0][1] == "2×2" and [x["pcs"] for x in p[0][2]] == [70, 67, 60] and float(p[0][3]) == 38.806, p)
    check("the day shows the lengths and 197 pieces", lambda: expect(m.locator(".steppane")).to_contain_text("(197 pcs)"))
    m.click("#addProd"); sheet(m, {"item": "Rump loading"})
    check("production without CFT is 'not measured'", lambda: expect(m.locator(".steppane")).to_contain_text("not measured"))
    m.click("[data-step='in']"); m.wait_for_selector("#addIn"); m.click("#addIn")
    sheet(m, {"sup": "=other", "from_name": "Tonam", "vehicle_no": "AP39 TM 6924", "wood": "Mango", "permit_no": "TP-4411", "qty": 5240, "qty_unit": "Kg"})
    ok("incoming load with the transit permit / bill number", db("select vehicle_no, permit_no, rate from public.mill_incoming where day=%s", (Y,)) == [("AP39TM6924", "TP-4411", None)])
    m.click("[data-step='out']"); m.wait_for_selector("#addOut"); m.click("#addOut")
    sheet(m, {"vehicle_no": "AP39UW8326", "item": "Palaks", "qty": 50, "qty_unit": "CFT", "rate": 1100, "permit_no": "B-12"})
    ok("outgoing load with a sale rate: 50 × 1,100 = ₹55,000", db("select sale_value, permit_no from public.mill_outgoing where day=%s", (Y,)) == [(55000, "B-12")])
    m.click("[data-step='cash']"); m.wait_for_selector("#cashOut"); m.click("#cashOut")
    sheet(m, {"category": "Expense", "item": "Diesel", "qty": 10, "qty_unit": "=L", "amount": 1000})
    m.click("#cashOut"); sheet(m, {"category": "Tea", "amount": 80})
    ok("expenditure with item and quantity; Tea as its own category", db("select category, item, qty, qty_unit, amount from public.mill_cash where day=%s and category in ('Expense','Tea') order by id", (Y,)) == [("Expense", "Diesel", 10, "L", 1000), ("Tea", None, None, None, 80)])
    check("the cash book shows 'Diesel 10 L'", lambda: expect(m.locator(".steppane")).to_contain_text("Diesel 10 L"))
    shot(m, "02_earlier_day_cash")
    m.fill("#dayNote", "Typed from the register")
    check("all five parts done", lambda: expect(m.locator(".step.ok")).to_have_count(5))
    m.click("#daySave"); m.wait_for_timeout(900)
    ok("Mani saves yesterday", db("select holiday from public.mill_days where unit_id=%s and day=%s", (A, Y)) == [(False,)])
    check("saved: locked for Mani (ask the owner), no add buttons", lambda: (expect(m.locator(".banner.green")).to_contain_text("ask the owner to reopen"), expect(m.locator("#cashOut")).to_have_count(0)))
    shot(m, "03_saved_locked")
    m.goto(BASE + f"#/m/u/{A}/d/{D(12)}"); m.wait_for_timeout(1200)
    check("12 days back: red, only the owner", lambda: (expect(m.locator(".banner.red")).to_contain_text("only the owner"), expect(m.locator("#daySave")).to_have_count(0)))
    # a holiday still shows the parts
    m.goto(BASE + f"#/m/u/{A}/d/{WD(4)}"); m.wait_for_selector(".steps", timeout=8000)
    check("a holiday still shows the five parts", lambda: (expect(m.locator(".banner.blue")).to_contain_text("Holiday"), expect(m.locator(".steps")).to_be_visible()))
    # ============================================================ the week like the register
    m.goto(BASE + f"#/m/u/{A}/week"); m.wait_for_selector("#mwPdf")
    for _ in range(2): m.click("#mwPrev"); m.wait_for_timeout(900); m.wait_for_selector("#mwPdf")
    check("last week's group subtotals as on the paper: 12,050 and 10,050", lambda: (expect(m.locator("tr.sub", has_text="Group 1")).to_contain_text("12,050"), expect(m.locator("tr.sub", has_text="Group 2")).to_contain_text("10,050")))
    check("the weekly abstract: 12,050 + 10,050 + NMR 3,950 + expenses 3,410 + tea 500 = ₹29,960", lambda: (expect(m.locator(".abs .tot.big")).to_contain_text("29,960"), expect(m.locator(".abs")).to_contain_text("3,410"), expect(m.locator(".abs")).to_contain_text("3,950")))
    check("the NMR row shows the men and women per day", lambda: expect(m.locator("table.attg tbody tr", has_text="Outside labour")).to_contain_text("6"))
    shot(m, "04_week_like_register")
    with m.expect_download(timeout=20000) as dl:
        m.click("#mwPdf")
    ok("the week register PDF downloads", dl.value.suggested_filename.endswith(".pdf"), dl.value.suggested_filename)
    # this week: tap boxes and mark a day
    for _ in range(2): m.click("#mwNext"); m.wait_for_timeout(900); m.wait_for_selector("#mwPdf")
    wid = db("select id from public.mill_workers where name='Gowri'")[0][0]
    day2 = D(2) if (T - dt.timedelta(days=2)) >= WS + dt.timedelta(days=14) else TODAY
    cell = m.locator(f"[data-gc='{wid}|{day2}']")
    before = db("select mark from public.mill_attendance where worker_id=%s and day=%s", (wid, day2))
    cell.click(); m.wait_for_timeout(700)
    after = db("select mark from public.mill_attendance where worker_id=%s and day=%s", (wid, day2))
    order = ["", "present", "half", "absent", ""]
    ok("tapping a box moves the mark on (P → ½ → A → empty)", (after[0][0] if after else "") == order[order.index(before[0][0] if before else "") + 1], (before, after))
    hdr = m.locator(f"[data-allp='{TODAY}']")
    if hdr.count():
        hdr.click(); m.wait_for_timeout(900)
    ok("tapping a day's name marks everyone not yet marked as present", db("select count(*) from public.mill_attendance a join public.mill_workers w on w.id=a.worker_id where a.day=%s and w.unit_id=%s", (TODAY, A))[0][0] == 10)
    shot(m, "05_week_tap_marks")
    m.goto(BASE + f"#/m/u/{A}/pl"); m.wait_for_timeout(1200)
    check("Mani cannot open Profit or loss", lambda: truthy(not m.url.endswith("/pl"), m.url))

    # ============================================================ owner: profit or loss
    o = phone("owner"); login(o, "owner", "mill")
    o.goto(BASE + f"#/m/u/{A}/pl"); o.wait_for_selector("#plPdf", timeout=10000)
    for _ in range(2): o.click("#plPrev"); o.wait_for_timeout(900); o.wait_for_selector("#plPdf")
    # last week: sales 177,964.80 + 128,649.12 + 9,000 = 315,613.92; costs: wood 34,970 + wages 22,100 + NMR 3,950 + expenses 3,410 + tea 500 = 64,930
    check("last week: profit ₹2,50,683.92 (sales 3,15,613.92 − costs 64,930)", lambda: (expect(o.locator(".plres")).to_contain_text("Profit ₹2,50,683.92"), expect(o.locator(".plres")).to_contain_text("Sales ₹3,15,613.92"), expect(o.locator(".plres")).to_contain_text("Costs ₹64,930")))
    check("costs sorted biggest first, with the wood first", lambda: truthy(o.locator("details.plsec summary").first.inner_text().startswith("Wood bought"), o.locator("details.plsec summary").first.inner_text()))
    check("Why explains the result", lambda: (expect(o.locator("ul.why").first).to_contain_text("Biggest costs: Wood bought"), expect(o.locator("ul.why").first).to_contain_text("Sales ₹3,15,613.92 from 3 loads")))
    check("Check first: the load without a rate and the load without a sale value", lambda: (expect(o.locator(".banner.amber")).to_contain_text("1 incoming load has no rate"), expect(o.locator(".banner.amber")).to_contain_text("1 outgoing load has no sale rate")))
    shot(o, "06_pl_week")
    with o.expect_download(timeout=20000) as dl:
        o.click("#plXlsx")
    xp = "/tmp/tt_pl.xlsx"; dl.value.save_as(xp); pw_ = openpyxl.load_workbook(xp, data_only=True)["Profit or loss"]; pf_ = openpyxl.load_workbook(xp)["Profit or loss"]
    vals = {r[0].value: (r[1].value, pf_.cell(r[0].row, 2).value) for r in pw_.iter_rows() if r[0].value in ("Sales", "Costs", "Profit (minus = loss)", "Wood bought (incoming loads)")}
    check("3.26: profit or loss Excel: sales 3,15,613.92, costs 64,930, profit 2,50,683.92; sales, costs and profit are formulas", lambda: truthy(vals["Sales"][0] == 315613.92 and vals["Costs"][0] == 64930 and vals["Profit (minus = loss)"][0] == 250683.92
        and str(vals["Sales"][1]).startswith("=SUM(") and str(vals["Profit (minus = loss)"][1]).startswith("=B") and str(vals["Wood bought (incoming loads)"][1]).startswith("=SUM("), vals))
    o.click("#plStock"); sheet(o, {"day": WD(6), "value": 200000})
    o.click("#plNext"); o.wait_for_timeout(900); o.wait_for_selector("#plPdf"); o.click("#plStock"); sheet(o, {"day": str(WS + dt.timedelta(days=13)), "value": 150000})
    check("profit after stock is shown once both ends have a stock value", lambda: expect(o.locator(".card", has_text="Stock in the yard")).to_contain_text("Profit after stock"))
    o.click("[data-plk='month']"); o.wait_for_selector("#plPdf"); o.wait_for_timeout(400)
    check("Month view works", lambda: truthy(re.search(r"(January|February|March|April|May|June|July|August|September|October|November|December) \d{4}", o.locator("h3.grow").inner_text())))
    shot(o, "07_pl_month")
    with o.expect_download(timeout=20000) as dl:
        o.click("#plPdf")
    ok("the profit or loss PDF downloads", dl.value.suggested_filename.endswith(".pdf"), dl.value.suggested_filename)
    o.goto(BASE + "#/m"); o.wait_for_selector(".millcard", timeout=10000); o.wait_for_timeout(800)
    check("the owner's mill card shows this week's profit or loss", lambda: expect(o.locator(".millcard")).to_contain_text("This week"))
    # settings: 0 days back → today only
    o.goto(BASE + "#/settings"); o.wait_for_selector("#mBack"); o.fill("#mBack", "0"); o.click("#mBackSave"); o.wait_for_timeout(700)
    ok("the owner sets 'days back' to 0", db("select value from public.app_settings where key='mill_days_back'") == [(0,)])
    m2 = phone("mani2"); login(m2, "mani", "mill"); m2.wait_for_selector(".mcal", timeout=10000)
    m2.goto(BASE + f"#/m/u/{A}/d/{D(2)}"); m2.wait_for_timeout(1200)
    check("with 0 days back, an earlier day is the owner's only", lambda: expect(m2.locator(".banner.red")).to_contain_text("today"))
    # accountant: sees the profit or loss
    a = phone("acc"); login(a, "acc", "mill"); a.goto(BASE + f"#/m/u/{A}/pl"); a.wait_for_selector("#plPdf", timeout=10000)
    check("the accountant sees the profit or loss", lambda: expect(a.locator(".plres")).to_be_visible())
except Exception:
    traceback.print_exc(); results.append(False)
finally:
    errs = [e for e in console_errors if "favicon" not in e]
    ok("no JavaScript errors on any screen", not errs, errs[:5])
    try: browser.close(); pw.stop()
    except Exception: pass
    srv.terminate()
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
