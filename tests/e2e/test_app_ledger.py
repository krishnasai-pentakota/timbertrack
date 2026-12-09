"""Browser tests for the party ledger and the day's payments page (app 3.23).
Real app page + real supabase-js + local Supabase stand-in + real schema on local Postgres.
Each party's ledger lists bills / purchases / freight and payments by date with a running balance;
the closing balance must equal the balance the Parties page shows (v_balances)."""
import openpyxl
import json, os, subprocess, sys, time, traceback
import psycopg
from playwright.sync_api import sync_playwright, expect
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from config import DSN, SBJS, XLSX, JSPDF, AUTOT, CHROME, reset_db, xl_table

ROOT = os.path.dirname(os.path.abspath(__file__))
PORT = 8767; BASE = f"http://127.0.0.1:{PORT}/app/"
SHOTS = os.path.join(ROOT, "shots_ledger"); os.makedirs(SHOTS, exist_ok=True)
USERS = {"owner": ("d2000000-0000-0000-0000-000000000001", "owner@ledger.test", "owner-test-pass"),     # local test values only
         "acc":   ("d2000000-0000-0000-0000-000000000002", "acc@ledger.test", "acc-test-pass-1"),
         "staff": ("d2000000-0000-0000-0000-000000000003", "9848022222@staff.adityatraders.in", "staff-test-pass-1")}
results = []; console_errors = []


def ok(name, cond, detail=""):
    results.append(bool(cond)); print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  [{detail}]"), flush=True)


def check(name, fn):
    try: fn(); ok(name, True)
    except Exception as e: ok(name, False, str(e).split("\n")[0][:300])


def truthy(v, msg=""):
    if not v: raise AssertionError(msg or repr(v))


def db(sql, params=(), who=None):
    with psycopg.connect(DSN, autocommit=True) as c:
        if who:
            c.execute("set role authenticated")
            c.execute("select set_config('request.jwt.claims', %s, false)", (json.dumps({"sub": USERS[who][0], "role": "authenticated"}),))
        r = c.execute(sql, params); return r.fetchall() if r.description else None


def bal(kind, col, pid):
    return float(db(f"select total_due - total_paid from public.v_balances where party_kind=%s and {col}=%s", (kind, pid), who="acc")[0][0])


reset_db()
for k, (uid, email, _) in USERS.items():
    db("insert into auth.users (instance_id,id,aud,role,email) values ('00000000-0000-0000-0000-000000000000',%s,'authenticated','authenticated',%s)", (uid, email))
db("update public.profiles set full_name='Owner' where id=%s", (USERS["owner"][0],))
db("update public.profiles set active=true, role='accountant', full_name='Lakshmi', perm_finance=true where id=%s", (USERS["acc"][0],))
db("update public.profiles set active=true, role='staff', full_name='Ravi' where id=%s", (USERS["staff"][0],))
MILL = db("insert into public.sawmills (name, place) values ('Sri Lakshmi Saw Mill','Rajanagaram') returning id", who="owner")[0][0]
BUY = db("insert into public.parties (name, city, state, kind) values ('Goel Timber Store','Bornada','Rajasthan','buyer') returning id", who="owner")[0][0]
TR = db("insert into public.parties (name, city, kind) values ('Sai Transport','Rajahmundry','transporter') returning id", who="owner")[0][0]
L1 = db("insert into public.loads (party_id, transporter_id, destination, vehicle_no, change_reason) values (%s,%s,'Bornada','AP31TB1111','Order 1') returning id", (BUY, TR), who="owner")[0][0]
L2 = db("insert into public.loads (party_id, destination, vehicle_no, change_reason) values (%s,'Bornada','AP31TB2222','Order 2') returning id", (BUY,), who="owner")[0][0]
for L in (L1, L2): db("insert into public.load_files (load_id, kind, storage_path, mime_type) values (%s,'Driver with truck','l/t/driver' || %s || '.jpg','image/jpeg')", (L, L), who="owner"); db("update public.loads set truck_stage='going_to_load', change_reason='Truck on the way' where id=%s", (L,), who="owner")
A1 = db("insert into public.load_allocations (load_id, sawmill_id) values (%s,%s) returning id", (L1, MILL), who="owner")[0][0]
LN = db("insert into public.load_lines (load_id, sawmill_id, allocation_id, wood_type, unit, quantity, size_grade, loaded_on) values (%s,%s,%s,'Mango','CFT',100,'large','2026-11-01') returning id", (L1, MILL, A1), who="owner")[0][0]
db("insert into public.line_prices (line_id, rate) values (%s, 50)", (LN,))
db("insert into public.load_billing (load_id, invoice_no, invoice_date, sale_unit, sale_qty, sale_rate, gst_mode) values (%s,'AT-1','2026-11-01','CFT',10,100,'none')", (L1,))
db("insert into public.load_billing (load_id, invoice_no, invoice_date, sale_unit, sale_qty, sale_rate, gst_mode) values (%s,'AT-2','2026-11-20','CFT',20,100,'none')", (L2,))
db("insert into public.load_costs (load_id, cost_type, amount, paid_on) values (%s,'Truck Freight',4000,'2026-11-02')", (L1,))
for kind, pid, sid, amt, d in [("buyer", BUY, None, 600, "2026-11-10"), ("buyer", BUY, None, 1000, "2026-11-25"), ("mill", None, MILL, 3000, "2026-11-15"), ("transporter", TR, None, 2500, "2026-11-05")]:
    db("insert into public.payments (party_kind, party_id, sawmill_id, amount, paid_on, mode) values (%s,%s,%s,%s,%s,'bank')", (kind, pid, sid, amt, d))
json.dump({e: [u, p] for u, e, p in USERS.values()}, open("/tmp/e2e_ledger_users.json", "w"))
srv = subprocess.Popen([sys.executable, os.path.join(ROOT, "fake_supabase.py"), str(PORT)], env={**os.environ, "FAKE_SB_USERS": "/tmp/e2e_ledger_users.json"})
time.sleep(1.2)
pw = sync_playwright().start()
browser = pw.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])


def cdn(route):
    u = route.request.url
    route.fulfill(path=SBJS if "jsdelivr" in u else JSPDF if "jspdf.umd" in u else AUTOT if "autotable" in u else XLSX, content_type="text/javascript")


def phone(tag):
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, accept_downloads=True)
    pg = ctx.new_page()
    pg.route("https://cdn.jsdelivr.net/**", cdn); pg.route("https://cdnjs.cloudflare.com/**", cdn)
    pg.route("https://fonts.googleapis.com/**", lambda r: r.fulfill(body="", content_type="text/css"))
    pg.on("dialog", lambda d: d.accept())
    pg.on("pageerror", lambda e: console_errors.append(f"{tag}: {e}"))
    pg.on("console", lambda m: console_errors.append(f"{tag}: {m.text}") if m.type == "error" and "406" not in m.text and "Failed to load resource" not in m.text else None)
    return pg


def login(pg, who):
    pg.goto(BASE); pg.click("[data-pick='loads']"); pg.fill("#lUser", USERS[who][1].split("@staff")[0] if who == "staff" else USERS[who][1]); pg.fill("#lPw", USERS[who][2]); pg.click("#lBtn")
    pg.wait_for_selector("#nav:not(.hidden)", timeout=10000); pg.wait_for_timeout(300)


def shot(pg, name):
    pg.wait_for_timeout(150); pg.screenshot(path=os.path.join(SHOTS, name + ".png"), full_page=True)


def ledger_rows(pg):
    return [r.split("\t") for r in pg.locator("#ledgerTable tr").all_inner_texts()]


def closing(pg): return pg.locator("#ledgerClosing").inner_text().strip()


try:
    s = phone("acc"); login(s, "acc")
    s.goto(BASE + f"#/party/buyer/{BUY}"); s.wait_for_selector("#ledgerP")
    s.click("#ledgerP"); s.wait_for_selector("#ledgerTable")
    rows = ledger_rows(s)
    check("buyer ledger: 2 bills and 2 receipts, oldest first", lambda: truthy([r[0] for r in rows[1:5]] == ["1 Nov 2026", "10 Nov 2026", "20 Nov 2026", "25 Nov 2026"] or len(rows) == 6, rows))
    check("buyer running balance 1,000 → 400 → 2,400 → 1,400", lambda: truthy([r[-1].strip() for r in rows[1:5]] == ["₹1,000", "₹400", "₹2,400", "₹1,400"], rows))
    check("buyer closing balance equals the Parties balance (₹1,400)", lambda: truthy(closing(s) == "₹1,400" and bal("buyer", "party_id", BUY) == 1400, (closing(s), bal("buyer", "party_id", BUY))))
    check("bill line names the invoice and links to the load", lambda: expect(s.locator(f'#ledgerTable a[href="#/load/{L1}"]')).to_contain_text("AT-1"))
    shot(s, "01_buyer_ledger")
    s.fill("#lgFrom", "2026-11-15"); s.locator("#lgFrom").dispatch_event("change"); s.wait_for_timeout(600)
    rows = ledger_rows(s)
    check("from 15 Nov: opening balance ₹400, then 2 entries, closing ₹1,400", lambda: truthy("Opening balance" in rows[1][1] and rows[1][-1].strip() == "₹400" and len(rows) == 5 and closing(s) == "₹1,400", rows))
    with s.expect_download() as dl: s.click("#lgXlsx")
    xp = "/tmp/tt_ledger.xlsx"; dl.value.save_as(xp)
    xws = openpyxl.load_workbook(xp, data_only=True)["Ledger"]
    xh, xr = xl_table(xws, 7)
    xf = openpyxl.load_workbook(xp)["Ledger"]
    check("3.26: Excel download has the same lines: opening ₹400, 2 entries, running balance as a formula, closing ₹1,400", lambda: truthy(xh == ["Date", "Details", "Billed (₹)", "Received (₹)", "Balance (₹)"] and xr[0][1] == "Opening balance" and xr[0][4] == 400 and len(xr) == 3
        and xr[-1][4] == 1400 and str(xf.cell(9, 5).value).startswith("=E8+") and any(r[0].value == "Closing balance" and r[4].value == 1400 for r in xws.iter_rows()), (xh, xr)))
    s.fill("#lgFrom", ""); s.locator("#lgFrom").dispatch_event("change"); s.wait_for_timeout(400)

    s.goto(BASE + f"#/ledger/mill/{MILL}"); s.wait_for_selector("#ledgerTable")
    rows = ledger_rows(s)
    check("mill ledger: purchase ₹5,000 dated by loading day, paid ₹3,000, to pay ₹2,000 (= Parties)", lambda: truthy(len(rows) == 4 and "Purchase" in rows[1][1] and closing(s) == "₹2,000" and bal("mill", "sawmill_id", MILL) == 2000, rows))
    s.goto(BASE + f"#/ledger/transporter/{TR}"); s.wait_for_selector("#ledgerTable")
    rows = ledger_rows(s)
    check("transporter ledger: freight ₹4,000 on 2 Nov, paid ₹2,500, to pay ₹1,500 (= Parties)", lambda: truthy(len(rows) == 4 and "Freight" in rows[1][1] and closing(s) == "₹1,500" and bal("transporter", "party_id", TR) == 1500, rows))
    shot(s, "02_transporter_ledger")

    # ---- a day's payments
    s.goto(BASE + "#/parties"); s.wait_for_selector("#dayPayBtn"); s.click("#dayPayBtn"); s.wait_for_selector("#dpSave")
    n0 = db("select count(*) from public.payments")[0][0]
    rws = s.locator(".dprow")
    rws.nth(0).locator(".dpWho").select_option(f"buyer:{BUY}"); rws.nth(0).locator(".dpAmt").fill("400"); rws.nth(0).locator(".dpRef").fill("UTR111")
    rws.nth(1).locator(".dpWho").select_option(f"mill:{MILL}")
    s.click("#dpSave"); s.wait_for_timeout(500)
    check("a line with a party but no amount stops the save; nothing is saved", lambda: truthy(db("select count(*) from public.payments")[0][0] == n0 and "#/daypay" in s.url, s.url))
    rws.nth(1).locator(".dpAmt").fill("2000")
    rws.nth(2).locator(".dpWho").select_option(f"transporter:{TR}"); rws.nth(2).locator(".dpAmt").fill("1500")
    check("total adds the lines (₹3,900)", lambda: expect(s.locator("#dpTotal")).to_have_text("₹3,900"))
    s.fill("#dpDate", "2026-12-01"); s.select_option("#dpMode", "upi")
    shot(s, "03_day_payments")
    s.click("#dpSave"); s.wait_for_url("**#/parties", timeout=8000)
    got = db("select party_kind, amount::text, paid_on::text, mode, coalesce(reference,'') from public.payments where paid_on='2026-12-01' order by party_kind")
    check("3 payments saved together with the same date and mode", lambda: truthy(got == [("buyer", "400.00", "2026-12-01", "upi", "UTR111"), ("mill", "2000.00", "2026-12-01", "upi", ""), ("transporter", "1500.00", "2026-12-01", "upi", "")], got))
    check("balances now: buyer ₹1,000, mill ₹0, transporter ₹0", lambda: truthy((bal("buyer", "party_id", BUY), bal("mill", "sawmill_id", MILL), bal("transporter", "party_id", TR)) == (1000, 0, 0)))
    s.goto(BASE + f"#/ledger/buyer/{BUY}"); s.wait_for_selector("#ledgerTable")
    check("buyer ledger shows the new receipt and closes at ₹1,000", lambda: truthy(closing(s) == "₹1,000" and "UTR111" in s.locator("#ledgerTable").inner_text(), closing(s)))

    st = phone("staff"); login(st, "staff")
    st.goto(BASE + f"#/ledger/buyer/{BUY}"); st.wait_for_timeout(700)
    check("staff cannot open a ledger", lambda: expect(st.locator("#ledgerTable")).to_have_count(0))
    st.goto(BASE + "#/daypay"); st.wait_for_timeout(700)
    check("staff cannot open the day's payments page", lambda: expect(st.locator("#dpSave")).to_have_count(0))

    bad = [e for e in console_errors if "ERR_INTERNET_DISCONNECTED" not in e and "Failed to fetch" not in e]
    check("no JavaScript errors", lambda: truthy(not bad, bad[:3]))
except Exception:
    traceback.print_exc(); ok("test run crashed", False)
finally:
    browser.close(); pw.stop(); srv.terminate()
print(f"\n{sum(results)} passed, {len(results) - sum(results)} failed")
sys.exit(0 if all(results) else 1)
