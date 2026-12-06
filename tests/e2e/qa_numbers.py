"""Numbers check (QA, 4 Dec 2026): every total the app shows is compared with the same total worked out
directly in the database, as the same person. Run after qa_click_everything.py (it uses that sample database).
Local test values only (localhost, fake Supabase stand-in)."""
import json, os, re, subprocess, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import psycopg
from playwright.sync_api import sync_playwright
from config import DSN, SBJS, XLSX, JSPDF, AUTOT, CHROME, ROOT

PORT = 8783; BASE = f"http://127.0.0.1:{PORT}/app/"
conn = psycopg.connect(DSN, autocommit=True)
ids = dict(conn.execute("select email, id::text from public.profiles").fetchall())
res = []


def ok(name, cond, detail=""):
    res.append(bool(cond)); print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  [{detail}]"), flush=True)


def sql(email, q, p=()):
    with conn.cursor() as c:
        c.execute("set role authenticated"); c.execute("select set_config('request.jwt.claims', %s, false)", (json.dumps({"sub": ids[email], "role": "authenticated"}),))
        try: c.execute(q, p); return c.fetchall()
        finally: c.execute("reset role")


money = lambda s: float(re.sub(r"[^0-9.\-]", "", s) or 0)
num = lambda s: float(re.sub(r"[^0-9.\-]", "", s.replace("½", ".5")) or 0)
srv = subprocess.Popen([sys.executable, str(ROOT / "tests" / "e2e" / "fake_supabase.py"), str(PORT)], env={**os.environ, "FAKE_SB_USERS": "/tmp/qa_users.json"},
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(1.2)


def cdn(route):
    u = route.request.url
    route.fulfill(path=SBJS if "jsdelivr" in u else JSPDF if "jspdf.umd" in u else AUTOT if "autotable" in u else XLSX, content_type="text/javascript")


with sync_playwright() as p:
    br = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])

    def phone(email, app="loads"):
        pg = br.new_context(viewport={"width": 390, "height": 844}, accept_downloads=True).new_page()
        pg.route("https://cdn.jsdelivr.net/**", cdn); pg.route("https://cdnjs.cloudflare.com/**", cdn)
        pg.route("https://fonts.googleapis.com/**", lambda r: r.fulfill(body="", content_type="text/css"))
        pg.goto(BASE); pg.click(f"[data-pick='{app}']"); pg.fill("#lUser", email); pg.fill("#lPw", "qa-test-pass"); pg.click("#lBtn"); pg.wait_for_selector("#nav:not(.hidden)", timeout=15000)
        return pg

    OW, AC = "owner@adityatraders.demo", "accounts@adityatraders.demo"
    for who in (OW, AC):
        pg = phone(who); pg.goto(BASE + "#/"); pg.wait_for_selector(".tiles .tile"); pg.wait_for_timeout(800)
        stages = dict(sql(who, "select truck_stage, count(*) from public.loads group by 1"))
        shown = {b.get_attribute("data-goto"): int(num(b.locator(".n").inner_text())) for b in pg.locator(".tile[data-goto]").all() if b.get_attribute("data-goto") in stages or b.get_attribute("data-goto") in
                 ("planning", "truck_fixed", "under_loading", "loaded", "in_transit", "delivered", "completed")}
        ok(f"{who.split('@')[0]}: loads by stage on Home = the database", all(shown[k] == stages.get(k, 0) for k in shown), (shown, stages))
        bal = dict(sql(who, "select party_kind, coalesce(sum(total_due - total_paid), 0) from public.v_balances group by 1"))
        for label, kind in [("To collect from buyers", "buyer"), ("To pay sawmills", "mill"), ("To pay transporters", "transporter")]:
            t = pg.locator(".tile", has_text=label)
            ok(f"{who.split('@')[0]}: '{label}' on Home = the database", t.count() and abs(money(t.locator(".n").inner_text()) - float(bal.get(kind, 0))) < 0.01, (t.locator(".n").inner_text() if t.count() else None, bal.get(kind)))
        mon = time.strftime("%Y-%m")
        fr = sql(who, "select coalesce(sum(freight_total), 0), coalesce(sum(costs_total), 0) from public.v_loads where to_char(load_date, 'YYYY-MM') = %s and truck_stage <> 'cancelled'", (mon,))[0]
        t1, t2 = pg.locator(".tile", has_text="Truck freight this month"), pg.locator(".tile", has_text="Other expenses this month")
        ok(f"{who.split('@')[0]}: freight and other expenses this month on Home = the database", abs(money(t1.locator(".n").inner_text()) - float(fr[0])) < 0.01 and abs(money(t2.locator(".n").inner_text()) - float(fr[1] - fr[0])) < 0.01,
           (t1.locator(".n").inner_text(), t2.locator(".n").inner_text(), fr))
        pg.goto(BASE + "#/loads"); pg.wait_for_selector(".chip"); pg.wait_for_timeout(500)
        allc = int(num(pg.locator(".chip[data-f=all] .c").inner_text()))
        exp = sql(who, "select count(*) from public.loads where truck_stage <> 'cancelled'")[0][0]
        ok(f"{who.split('@')[0]}: Loads list 'All' count = the database (cancelled loads not counted)", allc == exp, (allc, exp))
        # Mill summary for November (the sample month)
        pg.goto(BASE + "#/m/sum"); pg.wait_for_selector("#sumXlsx"); pg.click("[data-per=month]"); pg.wait_for_selector("[data-per=month][aria-pressed=true]")
        pg.wait_for_selector("#sumXlsx"); pg.click("#pPrev"); pg.wait_for_function("document.querySelector('.card h3') && document.querySelector('.card h3').innerText.includes('November')"); pg.wait_for_selector("#sumXlsx")
        nov = sql(who, "select coalesce(sum(amount), 0), count(*) from public.mill_expenses where day between '2026-11-01' and '2026-11-30'")[0]
        runs = sql(who, "select count(*), coalesce(sum(km_end - km_start) filter (where km_start is not null and km_end is not null), 0) from public.vehicle_runs where day between '2026-11-01' and '2026-11-30'")[0]
        tiles = [t.locator(".n").inner_text() for t in pg.locator(".tiles .tile").all()]
        ok(f"{who.split('@')[0]}: Mill summary, November: spent, trips and km = the database", abs(money(tiles[0]) - float(nov[0])) < 0.01 and int(num(tiles[1])) == runs[0] and abs(num(tiles[2]) - float(runs[1])) < 0.05, (tiles, nov, runs))
        byk = dict((k, float(v)) for k, v in sql(who, "select kind, sum(amount) from public.mill_expenses where day between '2026-11-01' and '2026-11-30' group by 1"))
        names = {"mill": "Mill expense", "monthly": "Monthly expense", "driver": "Money to driver", "fuel": "Vehicle fuel", "repair": "Vehicle repair", "vehicle": "Other vehicle expense"}
        rows = {r.locator("td").first.inner_text(): money(r.locator("td").last.inner_text()) for r in pg.locator(".card", has_text="Money spent").locator("tr").all() if r.locator("td").count()}
        ok(f"{who.split('@')[0]}: Mill summary by kind = the database", all(abs(rows.get(names[k], -1) - v) < 0.01 for k, v in byk.items()), (rows, byk))
        if who == OW:
            att = sql(who, """select w.name, sum(case a.mark when 'present' then 1 when 'half' then 0.5 else 0 end), count(*) filter (where a.mark = 'absent'), count(*) filter (where a.overtime)
                              from public.mill_attendance a join public.mill_workers w on w.id = a.worker_id where a.day between '2026-11-01' and '2026-11-30' group by 1""")
            shown_w = {r.locator("td").nth(0).inner_text(): (num(r.locator("td").nth(1).inner_text()), r.locator("td").nth(3).inner_text(), r.locator("td").nth(4).inner_text()) for r in pg.locator(".card", has_text="Mill workers").locator("tr").all() if r.locator("td").count() >= 5}
            ok("owner: Mill summary, workers' days, absences and OT = the database", all(n in shown_w and abs(shown_w[n][0] - float(d)) < 0.01 and int(shown_w[n][1] or 0) == a and int(shown_w[n][2] or 0) == o for n, d, a, o in att), (shown_w, att))
            # Staff attendance, owner's week grid, week of 22 Nov (sample)
            pg.goto(BASE + "#/attendance"); pg.wait_for_selector("table.attg")
            for _ in range(4):
                if "22 Nov" in pg.locator(".card h3").first.inner_text(): break
                pg.click("#awPrev"); pg.wait_for_selector("table.attg"); pg.wait_for_timeout(300)
            st = dict((n, float(d)) for n, d in sql(who, """select p.full_name, sum(case a.mark when 'present' then 1 when 'half' then 0.5 else 0 end) from public.attendance a join public.profiles p on p.id = a.person_id
                                                          where a.day between '2026-11-22' and '2026-11-28' group by 1"""))
            got = {r.locator("td").first.locator("b").first.inner_text(): num(r.locator("td").first.locator(".tiny b").inner_text()) for r in pg.locator("table.attg tbody tr").all()}
            ok("owner: staff attendance week of 22 Nov, days worked per person = the database", all(abs(got.get(n, -1) - d) < 0.01 for n, d in st.items()), (got, st))
            # Van page, week of 22 Nov
            van = sql(who, "select id from public.vehicles where kind = 'van'")[0][0]
            pg.goto(BASE + f"#/m/veh/{van}"); pg.wait_for_selector("#vwPrev")
            for _ in range(4):
                if "22 Nov" in pg.locator(".card h3").first.inner_text(): break
                pg.click("#vwPrev"); pg.wait_for_selector("#vwPrev"); pg.wait_for_timeout(300)
            vr = sql(who, "select count(*), coalesce(sum(km_end - km_start), 0) from public.vehicle_runs where vehicle_id = %s and day between '2026-11-22' and '2026-11-28'", (van,))[0]
            vx = sql(who, "select coalesce(sum(amount), 0) from public.mill_expenses where vehicle_id = %s and day between '2026-11-22' and '2026-11-28'", (van,))[0][0]
            tl = [t.locator(".n").inner_text() for t in pg.locator(".tiles .tile").all()]
            ok("owner: van page, week of 22 Nov: trips, km and money = the database", int(num(tl[0])) == vr[0] and abs(num(tl[1]) - float(vr[1])) < 0.05 and abs(money(tl[2]) - float(vx)) < 0.01, (tl, vr, vx))
        pg.context.close()
    # 3.18: the Mills App, as the Sabbavaram supervisor: the week of 22 Nov (pay) and cash in hand = the database
    KT = "9848000011@staff.adityatraders.in"
    unit = sql(KT, "select id from public.mill_units")[0][0]
    pg = phone(KT, "mill"); pg.wait_for_selector(".mcal")
    cash = sql(KT, "select coalesce(sum(case when direction = 'in' then amount else -amount end), 0) from public.v_mill_cash where unit_id = %s and not by_owner", (unit,))[0][0]
    ok("supervisor: cash in hand on his mill's page = the database", abs(money(pg.locator(".tile.money", has_text="Cash in hand").locator(".n").inner_text()) - float(cash)) < 0.01, (pg.locator(".tile.money", has_text="Cash in hand").inner_text(), cash))
    pg.goto(BASE + f"#/m/u/{unit}/week"); pg.wait_for_selector("#mwPrev")
    for _ in range(4):
        if "22 Nov" in pg.locator(".card h3").first.inner_text(): break
        pg.click("#mwPrev"); pg.wait_for_selector("#mwPrev"); pg.wait_for_timeout(400)
    pay = sql(KT, """select coalesce(sum(case a.mark when 'present' then w.daily_wage when 'half' then w.daily_wage / 2 else 0 end + case when a.overtime then coalesce(w.ot_amount, 0) else 0 end), 0)
                     from public.mill_attendance a join public.mill_workers w on w.id = a.worker_id where w.unit_id = %s and a.day between '2026-11-22' and '2026-11-28'""", (unit,))[0][0]
    lab = sql(KT, "select coalesce(sum(amount), 0) from public.mill_labour where unit_id = %s and day between '2026-11-22' and '2026-11-28'", (unit,))[0][0]
    sub = pg.locator("tr.sub", has_text="Wages + NMR").inner_text().split("·")[-1]
    ok("supervisor: pay for the week of 22 Nov (half day = half, OT fixed, outside labour) = the database", abs(money(sub) - float(pay + lab)) < 0.01, (sub, pay, lab))
    exp = sql(KT, "select coalesce(sum(amount), 0) from public.mill_cash where unit_id = %s and direction = 'out' and category in ('Expense', 'Tea') and not by_owner and day between '2026-11-22' and '2026-11-28'", (unit,))[0][0]
    ok("supervisor (3.19): the weekly abstract = wages + NMR + expenses + tea in the database", abs(money(pg.locator(".abs .tot.big").inner_text()) - float(pay + lab + exp)) < 0.01, (pg.locator(".abs .tot.big").inner_text(), pay, lab, exp))
    wages = sql(KT, "select coalesce(sum(amount), 0) from public.mill_cash where unit_id = %s and category = 'Wages' and day = '2026-11-21'", (unit,))[0][0]
    pay15 = sql(KT, """select coalesce(sum(case a.mark when 'present' then w.daily_wage when 'half' then w.daily_wage / 2 else 0 end + case when a.overtime then coalesce(w.ot_amount, 0) else 0 end), 0)
                       from public.mill_attendance a join public.mill_workers w on w.id = a.worker_id where w.unit_id = %s and a.day between '2026-11-15' and '2026-11-21'""", (unit,))[0][0]
    pg.click("#mwPrev"); pg.wait_for_function("document.querySelector('.card h3') && document.querySelector('.card h3').innerText.includes('15 Nov')"); pg.wait_for_timeout(300)
    shown15 = money(pg.locator(".tile").nth(1).locator(".n").inner_text())
    ok("supervisor: the week of 15 Nov: workers' pay on screen = the database = the Saturday wages in the sample cash book", abs(shown15 - float(pay15)) < 0.01 and abs(float(wages) - float(pay15)) < 0.01, (shown15, pay15, wages))
    pg.goto(BASE + f"#/m/u/{unit}/sup"); pg.wait_for_selector("#addSup")
    bal = sql(KT, """select s.name, coalesce((select sum(case when c.direction = 'out' then c.amount else -c.amount end) from public.mill_cash c where c.supplier_id = s.id), 0)
                            - coalesce((select sum(i.amount) from public.mill_incoming i where i.supplier_id = s.id), 0) from public.mill_suppliers s where s.unit_id = %s""", (unit,))
    shown = {r.locator(".no").inner_text(): money(r.locator(".t1 b.num").inner_text()) for r in pg.locator(".loadc").all()}
    ok("supervisor: each wood supplier's balance = the database", all(abs(shown.get(n, -1) - abs(float(v))) < 0.01 for n, v in bal), (shown, bal))
    br.close()
srv.terminate()
print(f"\n{sum(res)} passed, {len(res) - sum(res)} failed")
sys.exit(0 if all(res) else 1)
