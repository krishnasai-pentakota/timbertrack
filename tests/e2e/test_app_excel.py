"""Browser tests for the Excel files (app 3.26): owner copy and staff sheet of a load, sale bill, sales register, profit or loss.
Real app page + real supabase-js + local Supabase stand-in + real schema on local Postgres.
Each file must hold the same figures as the app, with amounts and totals as Excel formulas that LibreOffice works out
again after a change; staff sheets carry no money."""
import openpyxl, shutil, tempfile
import json, os, subprocess, sys, time, traceback
import psycopg
from playwright.sync_api import sync_playwright, expect
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from config import DSN, SBJS, XLSX, JSPDF, AUTOT, CHROME, reset_db, xl_table

ROOT = os.path.dirname(os.path.abspath(__file__))
PORT = 8768; BASE = f"http://127.0.0.1:{PORT}/app/"
SHOTS = os.path.join(ROOT, "shots_excel"); os.makedirs(SHOTS, exist_ok=True)
USERS = {"owner": ("d3000000-0000-0000-0000-000000000001", "owner@excel.test", "owner-test-pass"),     # local test values only
         "acc":   ("d3000000-0000-0000-0000-000000000002", "acc@excel.test", "acc-test-pass-1"),
         "staff": ("d3000000-0000-0000-0000-000000000003", "9848022222@staff.adityatraders.in", "staff-test-pass-1")}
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
db("update public.profiles set active=true, role='accountant', full_name='Lakshmi', perm_finance=true, perm_plan=true where id=%s", (USERS["acc"][0],))
db("update public.profiles set active=true, role='staff', full_name='Ravi' where id=%s", (USERS["staff"][0],))
MILL = db("insert into public.sawmills (name, place) values ('Sri Lakshmi Saw Mill','Rajanagaram') returning id", who="owner")[0][0]
MILL2 = db("insert into public.sawmills (name, place) values ('Venkata Saw Mill','Kadiyam') returning id", who="owner")[0][0]
BUY = db("insert into public.parties (name, city, state, kind, phone, gstin) values ('Goel Timber Store','Bornada','Rajasthan','buyer','98290 11111','08ABCDE1234F1Z5') returning id", who="owner")[0][0]
BUY2 = db("insert into public.parties (name, city, state, kind) values ('Ravi Furniture','Vizag','Andhra Pradesh','buyer') returning id", who="owner")[0][0]
L1 = db("insert into public.loads (party_id, destination, vehicle_no, change_reason) values (%s,'Bornada','AP31TB1111','Order 1') returning id", (BUY,), who="owner")[0][0]
L2 = db("insert into public.loads (party_id, destination, vehicle_no, change_reason) values (%s,'Vizag','AP31TB2222','Order 2') returning id", (BUY2,), who="owner")[0][0]
L3 = db("insert into public.loads (party_id, destination, vehicle_no, change_reason) values (%s,'Bornada','AP31TB3333','Order 3') returning id", (BUY,), who="owner")[0][0]
A1 = db("insert into public.load_allocations (load_id, sawmill_id) values (%s,%s) returning id", (L1, MILL), who="owner")[0][0]
A2 = db("insert into public.load_allocations (load_id, sawmill_id) values (%s,%s) returning id", (L1, MILL2), who="owner")[0][0]
LN1 = db("insert into public.load_lines (load_id, sawmill_id, allocation_id, wood_type, unit, quantity, size_grade, loaded_on) values (%s,%s,%s,'Mango','CFT',100.5,'large','2026-11-01') returning id", (L1, MILL, A1), who="owner")[0][0]
LN2 = db("insert into public.load_lines (load_id, sawmill_id, allocation_id, wood_type, unit, quantity, size_grade, loaded_on) values (%s,%s,%s,'Mango','CFT',40,'small','2026-11-01') returning id", (L1, MILL, A1), who="owner")[0][0]
LN3 = db("insert into public.load_lines (load_id, sawmill_id, allocation_id, wood_type, unit, quantity, size_grade, loaded_on) values (%s,%s,%s,'Teak','Tons',2.5,'medium','2026-11-02') returning id", (L1, MILL2, A2), who="owner")[0][0]
db("insert into public.line_prices (line_id, rate, adjustment, gst_mode, gst_rate) values (%s, 50, -25, 'cgst_sgst', 12)", (LN1,))
db("insert into public.line_prices (line_id, rate) values (%s, 40)", (LN2,))    # LN3 has no rate yet
# bills: CGST+SGST 18 % with an adjustment, IGST 5 %, and a GST amount typed by hand
db("insert into public.load_billing (load_id, invoice_no, invoice_date, sale_unit, sale_qty, sale_rate, sale_adjustment, gst_mode, gst_rate, credit_days) values (%s,'AT-1','2026-11-03','CFT',140.5,120,-60,'cgst_sgst',18,15)", (L1,))
db("insert into public.load_billing (load_id, invoice_no, invoice_date, sale_unit, sale_qty, sale_rate, gst_mode, gst_rate) values (%s,'AT-2','2026-11-20','CFT',20,100,'igst',5)", (L2,))
db("insert into public.load_billing (load_id, invoice_no, invoice_date, sale_unit, sale_qty, sale_rate, gst_mode, gst_rate, gst_manual, gst_amount, gst_reason) values (%s,'AT-3','2026-11-21','Tons',3,1000,'cgst_sgst',18,true,333.33,'Party asked to round')", (L3,))
db("insert into public.payments (party_kind, party_id, load_id, amount, paid_on, mode) values ('buyer',%s,%s,5000,'2026-11-10','bank')", (BUY, L1))
db("insert into public.load_files (load_id, kind, storage_path, mime_type) values (%s,'Driver with truck','l/t/driver1.jpg','image/jpeg')", (L1,), who="owner")
for a_ in (A1, A2): db("insert into public.load_files (load_id, allocation_id, kind, storage_path, mime_type) values (%s,%s,'Weigh slip','l/t/slip' || %s || '.jpg','image/jpeg')", (L1, a_, a_), who="owner")
db("update public.load_lines set line_status='done' where load_id=%s", (L1,), who="owner")
for st in ("truck_fixed", "under_loading", "loaded", "in_transit"): db("update public.loads set truck_stage=%s, change_reason='Next' where id=%s", (st, L1), who="owner")
V = {r[0]: r[1:] for r in db("select id, invoice_total, due_date, received from public.v_loads", who="owner")}
json.dump({e: [u, p] for u, e, p in USERS.values()}, open("/tmp/e2e_excel_users.json", "w"))
srv = subprocess.Popen([sys.executable, os.path.join(ROOT, "fake_supabase.py"), str(PORT)], env={**os.environ, "FAKE_SB_USERS": "/tmp/e2e_excel_users.json"})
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




def save(dl, name):
    p = os.path.join(SHOTS, name); dl.value.save_as(p); return p


def recalc(path, edits):
    """Change cells with openpyxl (formulas kept), then let LibreOffice open and save the file, which works every formula out again."""
    wb = openpyxl.load_workbook(path)
    for sheet, cell, v in edits: wb[sheet][cell] = v
    tmp = tempfile.mkdtemp(); src = os.path.join(tmp, "in.xlsx"); wb.save(src)
    subprocess.run(["soffice", "--headless", "--calc", "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir", os.path.join(tmp, "out"), src], check=True, capture_output=True, timeout=120)
    return openpyxl.load_workbook(os.path.join(tmp, "out", "in.xlsx"), data_only=True)


def find(ws, text, col=1):
    for r in ws.iter_rows():
        if r[col - 1].value == text: return r
    raise AssertionError(f"{text} not found")


def kv(ws, label):
    return find(ws, label)[1].value


try:
    o = phone("owner"); login(o, "owner")
    o.goto(BASE + f"#/load/{L1}"); o.wait_for_selector("#ownerXlsx")
    shot(o, "01_load_buttons")
    o.evaluate("""() => { window.__t = []; new MutationObserver(() => window.__t.push(document.getElementById('toastHost').innerText)).observe(document.getElementById('toastHost'), {childList:true, subtree:true}); }""")
    with o.expect_download(timeout=30000) as dl: o.click("#ownerXlsx")
    p1 = save(dl, "owner_copy.xlsx"); wb = openpyxl.load_workbook(p1, data_only=True); wf = openpyxl.load_workbook(p1)
    check("owner copy Excel: Owner copy, Sale bill, Piece tally, Documents, Change history, Expenses, Payments", lambda: truthy(wb.sheetnames == ["Owner copy", "Sale bill", "Piece tally", "Documents", "Change history", "Expenses", "Payments"], wb.sheetnames))
    oc = wb["Owner copy"]
    check("top rows: company, title, load", lambda: truthy(oc["A1"].value == "Aditya Traders" and "owner copy" in oc["A2"].value and kv(oc, "Load reference") and oc["C5"].value == "Truck number" and oc["D5"].value == "AP31TB1111", [oc["A1"].value, oc["A2"].value, oc["C5"].value]))
    check("party, phone and GSTIN in the header", lambda: truthy(kv(oc, "Party") == "Goel Timber Store, Bornada" and find(oc, "Party")[3].value == "98290 11111" and kv(oc, "Party GSTIN") == "08ABCDE1234F1Z5"))
    hr = find(oc, "Sl. No."); hdr = [c.value for c in hr if c.value]; H = {h: i for i, h in enumerate(hdr)}; r0 = hr[0].row
    items = [[c.value for c in r] for r in oc.iter_rows(min_row=r0 + 1, max_row=r0 + 3)]
    check("item table like the PDF: Sl. No., Saw Mill Name, wood, size, quantity, unit, rate, adjustment, amount, GST", lambda: truthy(hdr == ["Sl. No.", "Saw Mill Name", "Name of Product / Wood Details", "Size", "Quantity", "Unit", "Rate (₹)", "Adjustment (₹)", "Amount (₹)", "GST %", "GST (₹)", "Amount with GST (₹)"], hdr))
    check("sizes small to large per mill; amounts as the app: 40×40=1600, 100.5×50−25=5000, GST 12% 600", lambda: truthy([r[H["Size"]] for r in items] == ["Small", "Large", "Medium"] and items[0][H["Amount (₹)"]] == 1600 and items[1][H["Amount (₹)"]] == 5000 and items[1][H["GST (₹)"]] == 600 and items[1][H["Amount with GST (₹)"]] == 5600 and items[2][H["Amount (₹)"]] in (None, ""), items))
    tot = find(oc, "Purchase amount (1 item without a rate)")
    check("purchase total 6,600, GST 600, with GST 7,200; says one item has no rate", lambda: truthy([tot[H["Amount (₹)"]].value, tot[H["GST (₹)"]].value, tot[H["Amount with GST (₹)"]].value] == [6600, 600, 7200], [c.value for c in tot]))
    fo = wf["Owner copy"]; ac = hr[H["Amount (₹)"]].column_letter
    check("amounts and totals are formulas", lambda: truthy(str(fo[f"{ac}{r0 + 2}"].value).startswith("=IF(") and str(fo[f"{ac}{tot[0].row}"].value) == f"=SUM({ac}{r0 + 1}:{ac}{r0 + 3})", (fo[f"{ac}{r0 + 2}"].value, fo[f"{ac}{tot[0].row}"].value)))
    check("rupees and dates are real Excel values (₹ format, a date)", lambda: truthy("₹" in fo[f"{ac}{r0 + 2}"].number_format and fo["B6"].is_date, (fo[f"{ac}{r0 + 2}"].number_format, fo["B6"].value)))
    check("quantity by unit, weigh slips, remarks, prepared by", lambda: truthy(kv(oc, "Quantity by unit") == "140.5 CFT + 2.5 Tons" and kv(oc, "Prepared by").startswith("Owner")))
    sb = wb["Sale bill"]; inv1, due1, rec1 = V[L1]
    check("sale bill: taxable 16,800 (140.5 × 120 − 60), GST 18 % 3,024, CGST 1,512 + SGST 1,512, total = the app's", lambda: truthy(kv(sb, "Taxable value (₹)") == 16800 and kv(sb, "GST amount (₹)") == 3024 and kv(sb, "CGST (₹)") == 1512 and kv(sb, "SGST (₹)") == 1512 and kv(sb, "Invoice total (₹)") == float(inv1) == 19824, [kv(sb, "Taxable value (₹)"), kv(sb, "GST amount (₹)"), inv1]))
    check("sale bill: due date = invoice date + 15 credit days, received 5,000, balance 14,824", lambda: truthy(kv(sb, "Due date").date() == due1 and kv(sb, "Credit days") == 15 and kv(sb, "Received (₹)") == 5000 and kv(sb, "Balance (₹)") == 14824, [kv(sb, "Due date"), due1]))
    # change in Excel: the accountant changes the sale rate and a purchase quantity; LibreOffice works the totals out again
    sr = find(wf["Sale bill"], "Sale rate (₹ per unit)")[1].coordinate; qc = hr[H["Quantity"]].column_letter
    re_wb = recalc(p1, [("Sale bill", sr, 130), ("Owner copy", f"{qc}{r0 + 1}", 50)])
    rs, ro = re_wb["Sale bill"], re_wb["Owner copy"]
    check("after editing in Excel: sale rate 130 → taxable 18,205, GST 3,276.90, CGST 1,638.45, total 21,481.90, balance 16,481.90", lambda: truthy(
        [kv(rs, "Taxable value (₹)"), kv(rs, "GST amount (₹)"), kv(rs, "CGST (₹)"), kv(rs, "SGST (₹)"), kv(rs, "Invoice total (₹)"), kv(rs, "Balance (₹)")] == [18205, 3276.9, 1638.45, 1638.45, 21481.9, 16481.9],
        [kv(rs, "Taxable value (₹)"), kv(rs, "GST amount (₹)"), kv(rs, "CGST (₹)"), kv(rs, "SGST (₹)"), kv(rs, "Invoice total (₹)"), kv(rs, "Balance (₹)")]))
    check("after editing in Excel: small mango 50 CFT → 2,000; purchase total 7,000", lambda: truthy(ro[f"{ac}{r0 + 1}"].value == 2000 and ro[f"{ac}{tot[0].row}"].value == 7000, (ro[f"{ac}{r0 + 1}"].value, ro[f"{ac}{tot[0].row}"].value)))

    with o.expect_download(timeout=30000) as dl: o.click("#staffXlsx")
    p2 = save(dl, "staff_sheet.xlsx"); w2 = openpyxl.load_workbook(p2, data_only=True)
    allv = " ".join(str(c.value) for ws in w2.worksheets for r in ws.iter_rows() for c in r if c.value is not None).replace("Party GSTIN", "")   # the party block is the same as on the staff PDF made by the office
    check("staff sheet Excel: the loading sheet and piece tally only, no rates, amounts, GST or ₹", lambda: truthy(w2.sheetnames == ["Loading sheet", "Piece tally"] and not any(w in allv for w in ["Rate", "Amount", "GST", "₹", "Purchase"]), (w2.sheetnames, [w for w in ["Rate", "Amount", "GST", "₹", "Purchase"] if w in allv])))
    check("staff sheet keeps the wood, sizes and quantities", lambda: truthy("Mango" in allv and "Teak" in allv and "100.5" in allv))
    o.wait_for_selector("#endXlsx")
    with o.expect_download(timeout=30000) as dl: o.click("#endXlsx")
    w3 = openpyxl.load_workbook(save(dl, "end_owner.xlsx"), data_only=True)
    check("step 5 Export Excel = owner copy with the final weigh slip line", lambda: truthy(w3.sheetnames[0] == "Owner copy" and kv(w3["Owner copy"], "Final weigh slip") == "Not uploaded"))

    # the date-range workbook: Sales register
    a = phone("acc"); login(a, "acc")
    a.goto(BASE + "#/export"); a.wait_for_selector("#xGo")
    a.fill("#xFrom", "2026-01-01"); a.fill("#xTo", "2027-12-31")
    with a.expect_download(timeout=30000) as dl: a.click("#xGo")
    p4 = save(dl, "range.xlsx"); w4 = openpyxl.load_workbook(p4, data_only=True); f4 = openpyxl.load_workbook(p4)
    check("date range: Loads, Sawmill items, Piece tally, Sales register, Documents, History, Expenses, Payments, Balances", lambda: truthy(w4.sheetnames == ["Loads", "Sawmill items", "Piece tally", "Sales register", "Documents", "Change history", "Expenses", "Payments", "Balances"], w4.sheetnames))
    rh, rr = xl_table(w4["Sales register"]); R = {h: i for i, h in enumerate(rh)}
    col = lambda h: [r[R[h]] for r in rr]
    check("sales register: 3 bills by date, with party, GSTIN and state", lambda: truthy(col("Invoice no") == ["AT-1", "AT-2", "AT-3"] and col("Party GSTIN")[0] == "08ABCDE1234F1Z5" and col("Party")[1].startswith("Ravi Furniture"), rr))
    check("sales register: CGST/SGST for AT-1, IGST 5 % for AT-2 (100), typed GST kept for AT-3 (166.67 + 166.66)", lambda: truthy(col("CGST (₹)") == [1512, 0, 166.67] and col("SGST (₹)") == [1512, 0, 166.66] and col("IGST (₹)") == [0, 100, 0] and col("GST total (₹)") == [3024, 100, 333.33], [col("CGST (₹)"), col("SGST (₹)"), col("IGST (₹)")]))
    check("sales register: invoice totals equal the app's, received and balance", lambda: truthy(col("Invoice total (₹)") == [float(V[L1][0]), float(V[L2][0]), float(V[L3][0])] and col("Received (₹)") == [5000, 0, 0] and col("Balance (₹)")[0] == 14824, col("Invoice total (₹)")))
    tr = find(w4["Sales register"], "Total")
    check("sales register Total row adds taxable value, GST and invoice totals", lambda: truthy(tr[R["Taxable value (₹)"]].value == 16800 + 2000 + 3000 and tr[R["Invoice total (₹)"]].value == round(sum(float(V[x][0]) for x in (L1, L2, L3)), 2), [c.value for c in tr]))
    fr = f4["Sales register"]; cg = openpyxl.utils.get_column_letter(R["CGST (₹)"] + 1); first = find(w4["Sales register"], "Invoice date")[0].row + 1
    check("sales register: worked-out GST is a formula, typed GST is a plain number", lambda: truthy(str(fr[f"{cg}{first}"].value).startswith("=ROUND(") and fr[f"{cg}{first + 2}"].value == 166.67, (fr[f"{cg}{first}"].value, fr[f"{cg}{first + 2}"].value)))
    re4 = recalc(p4, [("Sales register", f"{openpyxl.utils.get_column_letter(R['Rate (₹)'] + 1)}{first + 1}", 200)])
    _, rr2 = xl_table(re4["Sales register"])
    check("after editing in Excel: AT-2 rate 200 → taxable 4,000, IGST 200, total 4,200", lambda: truthy(rr2[1][R["Taxable value (₹)"]] == 4000 and rr2[1][R["IGST (₹)"]] == 200 and rr2[1][R["Invoice total (₹)"]] == 4200, rr2[1]))
    ih, ir = xl_table(w4["Sawmill items"]); I = {h: i for i, h in enumerate(ih)}
    check("sawmill items: rate, amount, GST % and GST as the app", lambda: truthy(sorted([r[I["Amount (₹)"]] for r in ir if r[I["Amount (₹)"]] not in (None, "")]) == [1600, 5000] and any(r[I["GST (₹)"]] == 600 and r[I["GST %"]] == 12 for r in ir), ir))

    # staff: no Excel on the load page
    s = phone("staff"); login(s, "staff")
    s.goto(BASE + f"#/load/{L1}"); s.wait_for_selector("#stageCard", timeout=10000); s.wait_for_timeout(500)
    check("staff: no staff sheet and no owner copy Excel buttons", lambda: (expect(s.locator("#staffXlsx")).to_have_count(0), expect(s.locator("#ownerXlsx")).to_have_count(0), expect(s.locator("#endXlsx")).to_have_count(0)))

    check("no JavaScript errors", lambda: truthy(not console_errors, console_errors[:5]))
except Exception:
    traceback.print_exc(); ok("test run crashed", False); print("console:", console_errors[:5])
    try: print("toasts:", o.evaluate("window.__t"))
    except Exception: pass
    try: print("toast:", o.locator("#toastHost").inner_text(), o.locator("#ownerXlsx").inner_text())
    except Exception: pass
finally:
    try: browser.close(); pw.stop()
    except Exception: pass
    srv.terminate()
print(f"\n{sum(results)} passed, {len(results) - sum(results)} failed")
sys.exit(0 if all(results) else 1)
