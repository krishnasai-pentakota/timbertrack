"""Browser tests for app 3.18 (Krishna's sketches and the owner's answers, 6 Dec 2026).
Real app page + real supabase-js + local Supabase stand-in + the real schema on local Postgres. Phone-sized screens.
- Opening page: Loads App or Mills App, each with its own sign-in; a login for the other app is refused.
- Forgot password: the person asks, an owner approves and reads a 6-digit code, the person sets a new password with it.
- Mills App: a mill login lands on its own mill (month calendar); the day book's five parts; Save the day only when all
  are done; No data and Holiday; weekly pay (half day = half, fixed OT amount); suppliers' khata; cash book; the other
  mill's data is not reachable; the owner sees both mills and adds a new one.
- Loads App: Billing above Freight; freight paid by Aditya Traders or by the party; bills with or without GST
  (CGST + SGST or IGST); a sawmill's GST setting starts its item rates; purchase totals with GST."""
import json, os, re, subprocess, sys, time, traceback
import psycopg
from playwright.sync_api import sync_playwright, expect
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from config import DSN, SBJS, XLSX, JSPDF, AUTOT, CHROME, reset_db

ROOT = os.path.dirname(os.path.abspath(__file__))
PORT = 8765; BASE = f"http://127.0.0.1:{PORT}/app/"
SHOTS = os.path.join(ROOT, "shots_318"); os.makedirs(SHOTS, exist_ok=True)
# local test values only
USERS = {"owner": ("c0000000-0000-0000-0000-000000000001", "owner@adityatraders.test", "owner-test-pass", "owner", "Aditya"),
         "acc": ("c0000000-0000-0000-0000-000000000002", "acc@adityatraders.test", "acc-test-pass-1", "accountant", "Accountant"),
         "staff": ("c0000000-0000-0000-0000-000000000003", "9848000001@staff.adityatraders.in", "staff-test-pass-1", "staff", "Balu"),
         "supA": ("c0000000-0000-0000-0000-000000000004", "9848000101@staff.adityatraders.in", "mill-test-pass-1", "mill", "Suresh"),
         "supB": ("c0000000-0000-0000-0000-000000000005", "9848000102@staff.adityatraders.in", "mill-test-pass-2", "mill", "Ramu")}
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


def as_user(who, sql, params=()):
    with psycopg.connect(DSN) as c:
        c.execute("set local role authenticated")
        c.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps({"sub": USERS[who][0], "role": "authenticated"}),))
        r = c.execute(sql, params); return r.fetchall() if r.description else None


reset_db()
for k, (uid, email, _, role, name) in USERS.items():
    db("insert into auth.users (instance_id,id,aud,role,email) values ('00000000-0000-0000-0000-000000000000',%s,'authenticated','authenticated',%s)", (uid, email))
    db("update public.profiles set full_name=%s, role=%s, active=true, perm_finance=%s where id=%s", (name, role, role == "accountant", uid))
A = db("insert into public.mill_units (name, place) values ('Sabbavaram Mill', 'Sabbavaram') returning id")[0][0]
B = db("insert into public.mill_units (name, place) values ('Ramachandrapuram Mill', 'Ramachandrapuram') returning id")[0][0]
db("update public.mill_units set created_at = now() - interval '20 days'")
db("update public.profiles set perm_mill=true, perm_mill_att=true, mill_unit_id=%s where id=%s", (A, USERS["supA"][0]))
db("update public.profiles set perm_mill=true, perm_mill_att=true, mill_unit_id=%s where id=%s", (B, USERS["supB"][0]))
TODAY = str(db("select public.v2_today()")[0][0])
# The other mill keeps a book too: none of it may reach Suresh.
as_user("supB", "insert into public.mill_production (unit_id, day, item, qty) values (%s, %s, 'Secret planks', 99)", (B, TODAY))
as_user("supB", "insert into public.mill_cash (unit_id, day, direction, amount, category) values (%s, %s, 'in', 777, 'From owner')", (B, TODAY))
json.dump({u[1]: [u[0], u[2]] for u in USERS.values()}, open("/tmp/e2e_users.json", "w"))
subprocess.run("pkill -f fake_supabase.py", shell=True)
srv = subprocess.Popen([sys.executable, os.path.join(ROOT, "fake_supabase.py"), str(PORT)], env={**os.environ, "FAKE_SB_USERS": "/tmp/e2e_users.json"})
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
    # ============================================================ opening page and sign-in
    g = phone("guest"); g.goto(BASE); g.wait_for_selector(".appchoices")
    check("opening page: logo, tagline and the two apps", lambda: (expect(g.locator(".brandcard svg")).to_be_visible(), truthy(g.locator(".brandcard .tagline").text_content() == "From sawmills to markets"),
        expect(g.locator("[data-pick='loads']")).to_contain_text("Loads App"), expect(g.locator("[data-pick='mill']")).to_contain_text("Mills App")))
    shot(g, "01_opening")
    g.click("[data-pick='mill']")
    check("Mills App has its own sign-in", lambda: (expect(g.locator("#lBtn")).to_have_text("Sign in to Mills App"), expect(g.locator("#lForgot")).to_be_visible()))
    shot(g, "02_mill_signin")
    # a loads login on the Mills App is refused and sent to the Loads App
    g.fill("#lUser", "9848000001"); g.fill("#lPw", USERS["staff"][2]); g.click("#lBtn"); g.wait_for_timeout(1500)
    check("a Loads App login is refused on the Mills App", lambda: (expect(g.locator("#lMsg")).to_contain_text("Loads App"), expect(g.locator("#lBtn")).to_have_text("Sign in to Loads App")))
    g.context.close()

    # ============================================================ forgot password (owner approves with a code)
    f = phone("forgot"); f.goto(BASE); f.click("[data-pick='mill']"); f.click("#lForgot")
    f.fill("#fgUser", "9848000101"); f.click("#fgBtn"); f.wait_for_timeout(800)
    check("forgot password: the request is sent (without saying whether the login exists)", lambda: expect(f.locator("#fgMsg")).to_contain_text("Sent"))
    ok("the request is waiting for an owner", db("select count(*) from public.password_resets where status='pending'")[0][0] == 1)
    o = phone("owner"); login(o, "owner", "loads")
    o.wait_for_selector("#pwHelp [data-pwok]", timeout=8000)
    check("the owner sees the request on the home screen", lambda: expect(o.locator("#pwHelp")).to_contain_text("Suresh"))
    shot(o, "03_owner_pw_request", full=False)
    o.click("#pwHelp [data-pwok]"); o.wait_for_selector(".bigcode")
    code = re.sub(r"\D", "", o.locator(".bigcode").inner_text())
    ok("approving shows a 6-digit code once", len(code) == 6, code)
    shot(o, "04_owner_code", full=False)
    o.click("#sheetOk") if o.locator("#sheetOk").count() else o.click("#sheetCancel")
    f.click("[data-fs='code']"); f.fill("#fgUser", "9848000101"); f.fill("#fgCode", "000000" if code != "000000" else "111111"); f.fill("#fgPw", "new-mill-pass-1"); f.fill("#fgPw2", "new-mill-pass-1"); f.click("#fgBtn"); f.wait_for_timeout(900)
    check("a wrong code is refused", lambda: expect(f.locator("#fgMsg")).to_contain_text("Wrong code"))
    f.fill("#fgCode", code); f.fill("#fgPw", "new-mill-pass-1"); f.fill("#fgPw2", "new-mill-pass-1"); f.click("#fgBtn"); f.wait_for_timeout(900)
    check("the right code changes the password and goes back to sign-in", lambda: expect(f.locator("#lMsg")).to_contain_text("Password changed"))
    f.context.close()

    # ============================================================ Mills App: Suresh (Sabbavaram)
    s = phone("supA"); login(s, "supA", "mill", password="new-mill-pass-1")
    check("Suresh signs in with the new password and lands on his mill", lambda: (truthy(s.url.endswith(f"#/m/u/{A}"), s.url), expect(s.locator("#title")).to_contain_text("Sabbavaram Mill")))
    check("the month calendar shows the dates with today's book button", lambda: (expect(s.locator(".mcal .mc")).not_to_have_count(0), expect(s.locator(".bigday")).to_contain_text("Fill today's book")))
    check("past weekdays that were not filled are red", lambda: expect(s.locator(".mcal .mc-miss").first).to_be_visible())
    shot(s, "05_mill_month")
    check("Suresh's nav: Home, Today, Week, Suppliers (no Loads screens)", lambda: (expect(s.locator("#navMDay")).to_be_visible(), expect(s.locator("#navMAtt")).to_contain_text("Week"), expect(s.locator("#navMSup")).to_be_visible(), expect(s.locator("#navLoads")).to_be_hidden(), expect(s.locator("#navMExp")).to_be_hidden()))
    s.goto(BASE + f"#/m/u/{B}"); s.wait_for_timeout(1200)
    check("the other mill's page sends him back to his own mill", lambda: truthy(s.url.endswith(f"#/m/u/{A}"), s.url))
    leak = api(s, "supA", "new-mill-pass-1", "const out = {}; for (const t of ['mill_production','mill_cash','v_mill_cash','mill_units','mill_days']) { const r = await sb.from(t).select('*'); out[t] = (r.data||[]).map(x => x.unit_id ?? x.id); } return out;")
    check("through the API Suresh gets nothing of Ramachandrapuram", lambda: truthy(all(B not in v for v in leak.values()) and leak["mill_units"] == [A], leak))

    s.click(".bigday"); s.wait_for_selector(".steps")
    check("the day book opens on step 1, Attendance, with five steps", lambda: (expect(s.locator(".step")).to_have_count(5), expect(s.locator(".step.on")).to_contain_text("Attendance")))
    s.click("#daySave"); s.wait_for_timeout(400)
    check("Save the day is refused while parts are empty", lambda: expect(s.locator(".toast")).to_contain_text("Still to do"))
    # workers with wages
    for nm, wage, ot in [("Paparao", 600, 150), ("Appalaraju", 500, 100), ("Kondababu", 450, "")]:
        s.click("#addWorker"); sheet(s, {"name": nm, "work": "Sawyer" if nm == "Paparao" else "Helper", "daily_wage": wage, "ot_amount": ot})
    wid = {n: i for i, n in db("select id, name from public.mill_workers where unit_id=%s", (A,))}
    ok("three workers added with daily wage and OT amount", len(wid) == 3 and db("select daily_wage, ot_amount from public.mill_workers where name='Paparao'")[0] == (600, 150))
    s.click(f"[data-wm='{wid['Paparao']}|present']"); s.wait_for_timeout(600)
    s.click(f"[data-wm='{wid['Appalaraju']}|half']"); s.wait_for_timeout(600)
    s.click(f"[data-wmore='{wid['Paparao']}']"); sheet(s, {"overtime": True})
    check("attendance is not done until every worker is marked", lambda: expect(s.locator(".step[data-step='att']")).not_to_have_class(re.compile(r"\bok\b")))
    s.click(f"[data-wm='{wid['Kondababu']}|absent']"); s.wait_for_timeout(700)
    check("all marked: step 1 shows ✓", lambda: expect(s.locator(".step[data-step='att']")).to_have_class(re.compile(r"\bok\b")))
    s.click("#addLab"); sheet(s, {"men": 3, "work": "Unloading logs", "amount": 900, "fromCash": True})
    ok("outside labourers saved and their pay added to Cash out", db("select men, amount from public.mill_labour")[0] == (3, 900) and db("select category, amount from public.mill_cash where unit_id=%s", (A,)) == [("Outside labour", 900)])
    shot(s, "06_day_attendance")
    # 2 production
    s.click(".step[data-step='prod']"); s.wait_for_selector("#addProd")
    s.click("#addProd"); sheet(s, {"item": "Planks 3 × 2", "qty": 120, "qty_unit": "CFT"})
    check("production saved: step 2 ✓", lambda: (expect(s.locator(".steppane")).to_contain_text("Planks 3 × 2"), expect(s.locator(".step[data-step='prod']")).to_have_class(re.compile(r"\bok\b"))))
    # 3 incoming: a new supplier, rate gives the amount
    s.click(".step[data-step='in']"); s.click("#addIn")
    sheet(s, {"sup": "=new", "new_sup": "Ramana (Gajuwaka)", "vehicle_no": "ap31 tb 4455", "wood": "Eucalyptus", "qty": 4500, "qty_unit": "Kg", "rate": 6}, ok_btn=False)
    check("the incoming form shows the amount as you type", lambda: expect(s.locator("#inCalc")).to_contain_text("27,000"))
    s.click("#sheetOk"); s.wait_for_timeout(800)
    ok("incoming load saved with the new supplier; amount = qty × rate", db("select s.name, i.vehicle_no, i.amount from public.mill_incoming i join public.mill_suppliers s on s.id = i.supplier_id")[0] == ("Ramana (Gajuwaka)", "AP31TB4455", 27000))
    # 4 outgoing with money received
    s.click(".step[data-step='out']"); s.click("#addOut"); sheet(s, {"item": "Firewood", "qty": 6, "qty_unit": "Tons", "buyer": "Village hotel", "amount_received": 12000})
    # 5 cash book
    s.click(".step[data-step='cash']"); s.wait_for_selector("#cashIn")
    s.click("#cashIn"); sheet(s, {"category": "From owner", "amount": 20000, "description": "Given by Aditya garu"})
    s.click("#cashOut"); sheet(s, {"category": "Expense", "item": "Rope", "qty": 1, "amount": 350, "description": "for the logs"})
    sid = db("select id from public.mill_suppliers")[0][0]
    s.click("#cashOut"); sheet(s, {"category": "Advance to supplier", "sup": f"={sid}", "amount": 30000, "description": "Advance for logs"})
    s.click("#cashOut"); sheet(s, {"category": "Advance to supplier", "sup": f"={sid}", "by_owner": True, "amount": 10000})
    # 20000 + 12000 sale - 900 labour - 350 - 30000 = 750 (the owner's direct advance is not taken from the cash)
    check("cash book: the sale is money in; the owner's direct advance is not taken from the cash in hand", lambda: (expect(s.locator(".steppane")).to_contain_text("(from Outgoing)"), expect(s.locator(".steppane .tot.big")).to_contain_text("750")))
    shot(s, "07_day_cash")
    s.fill("#dayNote", "Went to Anakapalli for saw blades")
    check("all five parts done", lambda: expect(s.locator(".step.ok")).to_have_count(5))
    s.click("#daySave"); s.wait_for_timeout(900)
    md = db("select holiday, note, created_by::text from public.mill_days where unit_id=%s and day=%s", (A, TODAY))
    ok("Save the day closes the day with the supervisor's note", md == [(False, "Went to Anakapalli for saw blades", USERS["supA"][0])], md)
    check("the day shows Saved ✓", lambda: expect(s.locator(".banner.green")).to_contain_text("Day saved"))
    # 3.19: yesterday is not saved, so the supervisor can still fill it from the register; 10 days back only the owner can
    s.click(".daynav a[aria-label='Previous day']"); s.wait_for_timeout(900)
    check("an earlier unsaved day is open to the supervisor (3.19)", lambda: (expect(s.locator(".banner.amber").first).to_contain_text("Filling an earlier day"), expect(s.locator("#daySave")).to_have_count(1)))
    s.goto(BASE + f"#/m/u/{A}/d/" + str(__import__("datetime").date.fromisoformat(TODAY) - __import__("datetime").timedelta(days=10))); s.wait_for_timeout(1200)
    check("a day too far back is read-only for the supervisor", lambda: (expect(s.locator(".banner.red")).to_contain_text("only the owner"), expect(s.locator("#daySave")).to_have_count(0)))
    # week and pay: Paparao 600 + OT 150; Appalaraju half of 500; Kondababu absent; labour 900 → 1900
    s.goto(BASE + f"#/m/u/{A}/week"); s.wait_for_selector("#mwPdf")
    check("weekly pay: half day = half, OT fixed amount, outside labour; abstract adds the expense", lambda: (expect(s.locator("tr.sub").last).to_contain_text("1,900"), expect(s.locator("main")).to_contain_text("OT 1 × ₹150"), expect(s.locator(".abs .tot.big")).to_contain_text("2,250")))
    shot(s, "08_week_pay")
    with s.expect_download() as d: s.click("#mwPdf")
    ok("weekly pay PDF (downloads where sharing is not available)", d.value.suggested_filename.endswith(".pdf"), d.value.suggested_filename)
    with s.expect_download() as d2: s.click("#mwXlsx")
    ok("weekly Excel", d2.value.suggested_filename.endswith(".xlsx"))
    # suppliers' khata: gave 30000 + 10000 (owner) = 40000; got 27000 → 13000 advance with them
    s.goto(BASE + f"#/m/u/{A}/sup"); s.wait_for_selector("#addSup")
    check("suppliers: advance with them = advances − wood received", lambda: expect(s.locator(".loadc")).to_contain_text("13,000"))
    s.click(".loadc"); s.wait_for_selector("#advSup")
    check("supplier khata: You gave / You got / balance", lambda: (expect(s.locator(".tile").nth(0)).to_contain_text("40,000"), expect(s.locator(".tile").nth(1)).to_contain_text("27,000"), expect(s.locator("main")).to_contain_text("paid by owner")))
    shot(s, "09_supplier")
    s.goto(BASE + f"#/m/u/{A}/cash"); s.wait_for_selector("#mcPrev")
    check("cash book page: cash in hand now", lambda: expect(s.locator(".tot.big")).to_contain_text("750"))
    s.goto(BASE + f"#/m/u/{A}"); s.wait_for_selector(".mcal")
    check("today shows Saved on the calendar", lambda: expect(s.locator(".mc-now")).to_have_class(re.compile("mc-done")))
    # the Loads App refuses a mill login
    s.context.close()
    s2 = phone("supA-loads"); login(s2, "supA", "loads", password="new-mill-pass-1", expect_nav=False); s2.wait_for_timeout(1500)
    check("a mill login is refused on the Loads App", lambda: expect(s2.locator("#lMsg")).to_contain_text("Mills App"))
    s2.context.close()

    # ============================================================ owner: Mills home, a past day with No data, a holiday
    o.goto(BASE + "#/m"); o.wait_for_selector(".millcard")
    check("owner's Mills home: both mills with week's pay and cash", lambda: (expect(o.locator(".millcard")).to_have_count(2), expect(o.locator(".millcard", has_text="Sabbavaram")).to_contain_text("1,900"), expect(o.locator(".millcard", has_text="Sabbavaram")).to_contain_text("Today saved")))
    shot(o, "10_owner_mills")
    o.click("[data-addmill]"); sheet(o, {"name": "Anakapalli Mill", "place": "Anakapalli"})
    check("+ Add New Mill", lambda: expect(o.locator(".millcard")).to_have_count(3))
    yday = str(db("select public.v2_today() - 1")[0][0])
    o.goto(BASE + f"#/m/u/{B}/d/{yday}"); o.wait_for_selector(".steps")
    for k in ["att", "prod", "in", "out", "cash"]:
        o.click(f".step[data-step='{k}']"); o.wait_for_timeout(300); o.check(f"[data-nd='{k}']"); o.wait_for_timeout(300)
    o.click("#daySave"); o.wait_for_timeout(800)
    ok("the owner closes an earlier day with No data in every part", db("select att_none and prod_none and in_none and out_none and cash_none from public.mill_days where unit_id=%s and day=%s", (B, yday)) == [(True,)])
    d2day = str(db("select public.v2_today() - 2")[0][0])
    o.goto(BASE + f"#/m/u/{B}/d/{d2day}"); o.wait_for_selector(".steps")
    o.click("#dayHol"); o.wait_for_timeout(800)
    ok("a day saved as a holiday", db("select holiday from public.mill_days where unit_id=%s and day=%s", (B, d2day)) == [(True,)])
    check("a holiday shows on the day and on the calendar", lambda: expect(o.locator(".banner.blue")).to_contain_text("Holiday"))

    # ============================================================ 3.18.1: Mill staff are one mill only, whatever boxes were ticked
    o.goto(BASE + "#/team"); o.wait_for_selector("#addPerson"); o.click("#addPerson"); sheet(o, {"role": "Mill staff"})
    o.wait_for_selector("#sf_mill_unit_id")
    check("3.18.1: Add Mill staff shows only the two Mill boxes and the mill (no money, planning or logins)", lambda: (expect(o.locator("#sf_perm_mill")).to_have_count(1), expect(o.locator("#sf_perm_mill_att")).to_have_count(1),
        *[expect(o.locator("#sf_" + k)).to_have_count(0) for k in ("perm_finance", "perm_rates", "perm_expenses", "perm_plan", "perm_people")]))
    o.click("#sheetCancel")
    with psycopg.connect(DSN, autocommit=True) as c:   # as if an older Mill staff row had every box (Mani, 6 Dec 2026)
        c.execute("alter table public.profiles disable trigger profiles_mill_perms")
        c.execute("update public.profiles set perm_finance=true, perm_plan=true, perm_expenses=true, perm_rates=true, perm_people=true where id=%s", (USERS["supB"][0],))
        c.execute("alter table public.profiles enable trigger profiles_mill_perms")
    r2 = phone("supB"); login(r2, "supB", "mill"); r2.wait_for_selector(".mcal", timeout=10000)
    check("3.18.1: such a Mill staff login still lands on its own mill only: no Our mills, no Expenses, no Vehicles", lambda: (truthy(r2.url.endswith(f"#/m/u/{B}"), r2.url), expect(r2.locator(".millcard")).to_have_count(0),
        expect(r2.locator("#navMExp")).to_be_hidden(), expect(r2.locator("#navMVeh")).to_be_hidden(), expect(r2.locator(".appsw")).to_have_count(0)))
    r2.goto(BASE + "#/m"); r2.wait_for_timeout(900)
    check("3.18.1: ...and its Mills home goes straight back to its mill", lambda: truthy(r2.url.endswith(f"#/m/u/{B}"), r2.url))
    o.goto(BASE + "#/team"); o.wait_for_selector("#addPerson"); o.locator(".card", has_text="Ramu").locator("[data-edit]").click(); o.wait_for_selector("#sf_role")
    check("3.18.1: editing a Mill staff login: the money boxes are hidden and unticked", lambda: (expect(o.locator("#sf_perm_finance")).to_be_hidden(), truthy(not o.locator("#sf_perm_finance").is_checked())))
    o.click("#sheetOk"); o.wait_for_timeout(800)
    ok("3.18.1: saving it clears the old boxes in the database", db("select perm_finance or perm_plan or perm_expenses or perm_rates or perm_people from public.profiles where id=%s", (USERS["supB"][0],)) == [(False,)])
    r2.context.close()

    # ============================================================ Loads App: GST, freight paid by, billing above freight
    buyer = as_user("owner", "insert into public.parties (name, kind) values ('Mahaveer Wood Traders', 'buyer') returning id")[0][0]
    tr = as_user("owner", "insert into public.parties (name, kind) values ('Vizag Carriers', 'transporter') returning id")[0][0]
    mill = as_user("owner", "insert into public.sawmills (name) values ('Sri Lakshmi Saw Mill') returning id")[0][0]
    load = as_user("owner", "insert into public.loads (load_date, vehicle_no, transporter_id, party_id, truck_stage) values (%s, 'AP05TB2904', %s, %s, 'under_loading') returning id", (TODAY, tr, buyer))[0][0]
    as_user("owner", "insert into public.load_files (load_id, kind, storage_path) values (%s, 'Driver with truck', 't/d.jpg')", (load,))
    alloc = as_user("owner", "insert into public.load_allocations (load_id, sawmill_id) values (%s, %s) returning id", (load, mill))[0][0]
    line = as_user("owner", "insert into public.load_lines (load_id, sawmill_id, allocation_id, wood_type, unit, quantity, size_grade) values (%s, %s, %s, 'Country Wood', 'CFT', 100, 'large') returning id", (load, mill, alloc))[0][0]
    as_user("owner", "insert into public.load_costs (load_id, cost_type, amount) values (%s, 'Truck Freight', 40000)", (load,))
    # sawmill GST setting on the rates page
    o.goto(BASE + "#/rates"); o.wait_for_selector("#rMill"); o.select_option("#rMill", str(mill)); o.wait_for_selector("#rTax")
    o.click("#rTax"); sheet(o, {"gst_mode": "cgst_sgst", "gst_slab": "18"})
    check("the sawmill's GST setting is shown", lambda: expect(o.locator("main")).to_contain_text("GST 18% (CGST + SGST)"))
    o.goto(BASE + f"#/load/{load}"); o.wait_for_selector("#stageCard", timeout=10000)
    order = o.evaluate("() => [...document.querySelectorAll('main .card h3')].map(h => h.textContent)")
    check("Billing comes before Freight and expenses", lambda: truthy(order.index("Billing") < order.index("Freight and expenses"), order))
    o.click(f"[data-rate='{line}']"); o.wait_for_selector(".sheet")
    check("a new item rate starts with the sawmill's GST", lambda: (expect(o.locator(".sheet [data-seg='gst_mode'][data-v='cgst_sgst']")).to_have_attribute("aria-pressed", "true"), expect(o.locator(".sheet [data-seg='gst_slab'][data-v='18']")).to_have_attribute("aria-pressed", "true")))
    sheet(o, {"rate": 500}, ok_btn=False)
    check("rate form: CGST 9% and SGST 9% as you type", lambda: (expect(o.locator("#rateCalc")).to_contain_text("CGST 9%"), expect(o.locator("#rateCalc")).to_contain_text("59,000")))
    o.click("#sheetOk"); o.wait_for_timeout(900)
    ok("item amount with GST: 100 × 500 + 18% = 59,000", db("select amount, gst_amount, amount_with_gst from public.v_lines where id=%s", (line,))[0] == (50000, 9000, 59000))
    check("load page: purchase total with GST", lambda: expect(o.locator("main")).to_contain_text("Purchase total with GST"))
    ok("the sawmill's balance includes the GST", as_user("owner", "select total_due from public.v_balances where party_kind='mill' and sawmill_id=%s", (mill,))[0][0] == 59000)
    # bill with IGST 5%
    o.click("#editBill"); sheet(o, {"invoice_no": "AT-101", "sale_qty": 100, "sale_rate": 700, "gst_mode": "igst", "gst_slab": "5"}, ok_btn=False)
    check("bill form: IGST 5% and the total as you type", lambda: (expect(o.locator("#billCalc")).to_contain_text("IGST 5%"), expect(o.locator("#billCalc")).to_contain_text("73,500")))
    o.click("#sheetOk"); o.wait_for_timeout(900)
    ok("bill saved: the database works out IGST", db("select gst_mode, gst_rate, gst_amount from public.load_billing where load_id=%s", (load,))[0] == ("igst", 5, 3500))
    o.click("#editBill"); sheet(o, {"gst_mode": "cgst_sgst", "gst_slab": "other", "gst_other": 12})
    ok("change to CGST + SGST at another rate (12%)", db("select gst_mode, gst_rate, gst_amount from public.load_billing where load_id=%s", (load,))[0] == ("cgst_sgst", 12, 8400))
    check("billing card shows CGST 6% and SGST 6%", lambda: (expect(o.locator("main")).to_contain_text("CGST 6%"), expect(o.locator("main")).to_contain_text("SGST 6%"), expect(o.locator("main")).to_contain_text("Taxable value")))
    # 3.21 (owner, 7 Dec 2026): "Other" can be a typed GST amount, with a reason; the taxable value stays the full sale
    o.click("#editBill"); sheet(o, {"gst_slab": "other", "gst_other_by": "amt", "gst_manual_amount": 8450.50}, ok_btn=False)
    check("bill form: typed GST amount shows in the total as you type", lambda: expect(o.locator("#billCalc")).to_contain_text("78,450.5"))
    o.click("#sheetOk"); o.wait_for_timeout(600)
    check("a typed GST amount without a reason is refused", lambda: expect(o.locator(".sheet")).to_be_visible())
    sheet(o, {"gst_reason": "Rounding as the CA advised"})
    ok("typed GST saved with its reason, no rate", db("select gst_mode, gst_rate, gst_amount, gst_manual, gst_reason from public.load_billing where load_id=%s", (load,))[0] == ("cgst_sgst", None, 8450.50, True, "Rounding as the CA advised"))
    check("billing card shows CGST and SGST halves and the reason", lambda: (expect(o.locator("main")).to_contain_text("4,225.25"), expect(o.locator("main")).to_contain_text("GST typed by hand"), expect(o.locator("main")).to_contain_text("Rounding as the CA advised"), expect(o.locator("main")).to_contain_text("Taxable value")))
    o.click("#editBill"); o.wait_for_selector(".sheet")
    check("editing the bill reopens it on Other → Amount with the typed amount", lambda: (expect(o.locator(".sheet [data-seg='gst_other_by'][data-v='amt']")).to_have_attribute("aria-pressed", "true"), expect(o.locator("#sf_gst_manual_amount")).to_have_value("8450.5")))
    o.click("#sheetCancel"); o.wait_for_timeout(300)
    o.click("#editBill"); sheet(o, {"gst_mode": "none"})
    ok("without GST: no GST amount", db("select gst_mode, gst_amount from public.load_billing where load_id=%s", (load,))[0] == ("none", 0))
    # freight paid by Aditya Traders and by the party
    o.click("#addFrPay"); sheet(o, {"paid_by": "us", "amount": 25000})
    o.click("#addFrPay"); sheet(o, {"paid_by": "party", "amount": 10000})
    ok("freight payments record who paid", db("select paid_by, amount from public.payments where party_kind='transporter' order by id") == [("us", 25000), ("party", 10000)])
    check("freight card: paid by Aditya Traders, by the party, balance to transporter", lambda: (expect(o.locator(".freightkv")).to_contain_text("25,000"), expect(o.locator(".freightkv")).to_contain_text("10,000"), expect(o.locator(".freightkv")).to_contain_text("5,000")))
    check("the buyer's received amount is unchanged by the party's freight payment", lambda: truthy(as_user("owner", "select coalesce(received,0) from public.v_loads where id=%s", (load,))[0][0] == 0))
    shot(o, "11_load_billing_freight")
    o.set_viewport_size({"width": 1280, "height": 900}); o.wait_for_timeout(400); shot(o, "12_load_laptop", full=False)
    o.set_viewport_size({"width": 390, "height": 844})

    # ============================================================ loads staff: no mill, no GST, no freight
    st = phone("staff"); login(st, "staff", "loads")
    st.goto(BASE + f"#/load/{load}"); st.wait_for_selector("#stageCard", timeout=10000)
    body = st.locator("main").inner_text()
    check("staff load page: no GST, no freight, no money", lambda: truthy(not [w for w in ["GST", "₹", "Freight", "Billing", "paid by"] if w in body], body[:300]))
    st.goto(BASE + "#/m"); st.wait_for_timeout(900)
    check("loads staff cannot open the Mills App", lambda: truthy(not st.url.endswith("#/m"), st.url))
    sleak = api(st, "staff", USERS["staff"][2], "const out = {}; for (const t of ['sawmill_tax','mill_cash','mill_production','mill_suppliers','password_resets']) { const r = await sb.from(t).select('*'); out[t] = (r.data||[]).length; } return out;")
    check("through the API staff get no sawmill GST, no mill book and no password requests", lambda: truthy(all(v == 0 for v in sleak.values()), sleak))
    st.context.close()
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
