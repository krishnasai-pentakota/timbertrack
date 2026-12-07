"""Database tests for app 3.18 (migration 021), from Krishna's sketches and the owner's calls (5–6 Dec 2026):
- a mill login is tied to one mill and sees only that mill's book; loads people and mill people do not see each other;
- forgot password: anyone may ask, an owner approves and gets a 6-digit code, the code works once, for 30 minutes, 5 tries;
- freight paid to the transporter by Aditya Traders or by the party;
- bills with or without GST, slab, CGST + SGST or IGST (the database works out the GST);
- sawmills that give GST bills: owner only; the amount owed to the sawmill includes the GST;
- the mill day book: production, incoming, outgoing, cash book, outside labour, the day closes only when every part is done."""
import datetime as dt
import json, os, sys, uuid
import psycopg
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from config import DSN, ROOT, reset_db
reset_db()

U = {"owner": "f0000000-0000-0000-0000-000000000001", "owner2": "f0000000-0000-0000-0000-000000000002",
     "acc": "f0000000-0000-0000-0000-000000000003", "staff": "f0000000-0000-0000-0000-000000000004",
     "supA": "f0000000-0000-0000-0000-000000000005", "supB": "f0000000-0000-0000-0000-000000000006",
     "nounit": "f0000000-0000-0000-0000-000000000007"}
results = []
conn = psycopg.connect(DSN, autocommit=True)
if conn.execute("select to_regclass('public.mill_days')").fetchone()[0] is None:   # schema.sql older than 3.18
    conn.execute(open(os.path.join(ROOT.parent, "aditya-app", "supabase", "021_mill_book_logins_gst.sql")).read())


def ok(name, cond, detail=""):
    results.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  [{detail}]"), flush=True)


def run(who, sql, params=None, fetch=True):
    with conn.cursor() as c:
        if who == "anon":
            c.execute("set role anon")
        elif who:
            c.execute("set role authenticated")
            c.execute("select set_config('request.jwt.claims', %s, false)", (json.dumps({"sub": U[who], "role": "authenticated"}),))
        try:
            c.execute(sql, params)
            return c.fetchall() if fetch and c.description else None
        finally:
            c.execute("reset role"); c.execute("select set_config('request.jwt.claims', '', false)")


def err(who, sql, params=None):
    try:
        run(who, sql, params); return None
    except Exception as e:
        return str(e).split("\n")[0]


def one(who, sql, params=None):
    r = run(who, sql, params); return r[0][0] if r else None


def denied(e): return bool(e) and ("row-level security" in e or "permission denied" in e)


for k, uid in U.items():
    run(None, "insert into auth.users (instance_id, id, aud, role, email) values ('00000000-0000-0000-0000-000000000000', %s, 'authenticated', 'authenticated', %s)", (uid, f"{k.lower()}@staff.adityatraders.in"), fetch=False)
run(None, "update public.profiles set active=true, role='owner', full_name='Aditya' where id=%s", (U["owner"],), fetch=False)
run(None, "update public.profiles set active=true, role='owner', full_name='Bharat' where id=%s", (U["owner2"],), fetch=False)
run(None, "update public.profiles set active=true, role='accountant', perm_finance=true, full_name='Accountant' where id=%s", (U["acc"],), fetch=False)
run(None, "update public.profiles set active=true, role='staff', full_name='Balu' where id=%s", (U["staff"],), fetch=False)
A = one("owner", "insert into public.mill_units (name) values ('Sabbavaram Mill') returning id")
B = one("owner", "insert into public.mill_units (name) values ('Ramachandrapuram Mill') returning id")
for k, unit, name in [("supA", A, "Suresh"), ("supB", B, "Ramu"), ("nounit", None, "Old mill login")]:
    run(None, "update public.profiles set active=true, role='mill', perm_mill=true, perm_mill_att=true, full_name=%s, mill_unit_id=%s where id=%s", (name, unit, U[k]), fetch=False)
TODAY = one(None, "select public.v2_today()")
YDAY = TODAY - dt.timedelta(days=1)

print("\n-- 1. Logins for one mill; each side sees only its own people")
ok("the owner sees both mills", one("owner", "select count(*) from public.mill_units") == 2)
ok("Suresh (Sabbavaram) sees only his mill", run("supA", "select name from public.mill_units") == [("Sabbavaram Mill",)])
ok("loads staff see no mills", one("staff", "select count(*) from public.mill_units") == 0)
ok("a mill login without a mill sees no mill", one("nounit", "select count(*) from public.mill_units") == 0)
wA = one("supA", "insert into public.mill_workers (unit_id, name, daily_wage, ot_amount) values (%s, 'Paparao', 600, 150) returning id", (A,))
ok("Suresh adds a worker to his mill, with daily wage and OT amount", wA is not None)
e = err("supA", "insert into public.mill_workers (unit_id, name) values (%s, 'Stranger') returning id", (B,))
ok("Suresh cannot add a worker to the other mill", denied(e), e)
wB = one("supB", "insert into public.mill_workers (unit_id, name, daily_wage) values (%s, 'Venkat', 550) returning id", (B,))
ok("Ramu does not see Sabbavaram's workers", run("supB", "select name from public.mill_workers") == [("Venkat",)])
ok("Suresh marks his worker today", one("supA", "insert into public.mill_attendance (worker_id, day, mark, overtime) values (%s, %s, 'present', true) returning id", (wA, TODAY)) is not None)
e = err("supA", "insert into public.mill_attendance (worker_id, day, mark) values (%s, %s, 'present') returning id", (wB, TODAY))
ok("Suresh cannot mark the other mill's worker", denied(e), e)
ok("Ramu cannot read Sabbavaram's attendance", one("supB", "select count(*) from public.mill_attendance where worker_id = %s", (wA,)) == 0)
ok("the owner reads both mills' attendance", one("owner", "select count(*) from public.mill_attendance") == 1)
ok("Suresh changes Paparao's wage (owner or mill staff may)", run("supA", "update public.mill_workers set daily_wage = 650 where id = %s returning daily_wage", (wA,)) == [(650,)])
names = lambda who: sorted(r[0] for r in run(who, "select full_name from public.profiles"))
ok("loads staff see loads people and owners, not mill people", names("staff") == ["Accountant", "Aditya", "Balu", "Bharat"], names("staff"))
ok("Suresh sees the owners and himself, not loads staff or Ramu", names("supA") == ["Aditya", "Bharat", "Suresh"], names("supA"))
ok("the owner sees everyone", len(names("owner")) == 7)
ok("the accountant (office) sees everyone", len(names("acc")) == 7)

print("\n-- 2. Forgot password with the owner's approval")
ok("anyone (signed out) can ask for a reset", err("anon", "select public.request_password_reset('staff@staff.adityatraders.in')") is None)
ok("an unknown login gives no error and no request (nothing to guess from)",
   err("anon", "select public.request_password_reset('nobody@staff.adityatraders.in')") is None and one(None, "select count(*) from public.password_resets") == 1)
run("anon", "select public.request_password_reset('staff@staff.adityatraders.in')", fetch=False)
ok("asking twice while a request is open makes no second request", one(None, "select count(*) from public.password_resets") == 1)
rid = one(None, "select id from public.password_resets")
ok("owners see the request; staff and the accountant do not",
   one("owner", "select count(*) from public.password_resets") == 1 and one("staff", "select count(*) from public.password_resets") == 0 and one("acc", "select count(*) from public.password_resets") == 0)
e = err("acc", "select public.approve_password_reset(%s)", (rid,))
ok("the accountant cannot approve", e and "Only the owner" in e, e)
code = one("owner", "select public.approve_password_reset(%s)", (rid,))
ok("the owner approves and gets a 6-digit code", code and len(code) == 6 and code.isdigit(), code)
ok("only a hash of the code is kept", one(None, "select code_hash <> %s and length(code_hash) = 64 from public.password_resets where id = %s", (code, rid)))
e = err("anon", "select public.password_reset_redeem('staff@staff.adityatraders.in', %s)", (code,))
ok("signed-out users cannot call the redeem step directly (login service only)", denied(e), e)
e = err("staff", "select public.password_reset_redeem('staff@staff.adityatraders.in', %s)", (code,))
ok("signed-in users cannot call it either", denied(e), e)

def redeem(login, c):
    with conn.cursor() as cur:
        cur.execute("set role service_role")
        try:
            cur.execute("select public.password_reset_redeem(%s, %s)", (login, c)); j = cur.fetchone()[0]
            return ("ok", uuid.UUID(j["profile_id"])) if j.get("ok") else ("err", j.get("error", ""))
        except Exception as ex:
            return ("exception", str(ex).split("\n")[0])
        finally:
            cur.execute("reset role")


wrong = "000000" if code != "000000" else "111111"
r = redeem("staff@staff.adityatraders.in", wrong)
ok("a wrong code is refused and counted", r[0] == "err" and "Wrong code" in r[1] and one(None, "select attempts from public.password_resets where id = %s", (rid,)) == 1, r)
r = redeem("staff@staff.adityatraders.in", code)
ok("the right code returns Balu's login id", r == ("ok", uuid.UUID(U["staff"])), r)
ok("the request is then used", one(None, "select status from public.password_resets where id = %s", (rid,)) == "used")
r = redeem("staff@staff.adityatraders.in", code)
ok("the same code does not work twice", r[0] == "err", r)
run("anon", "select public.request_password_reset('staff@staff.adityatraders.in')", fetch=False)
rid2 = one(None, "select max(id) from public.password_resets")
code2 = one("owner", "select public.approve_password_reset(%s)", (rid2,))
for _ in range(5): redeem("staff@staff.adityatraders.in", wrong if code2 != wrong else "222222")
r = redeem("staff@staff.adityatraders.in", code2)
ok("after 5 wrong tries even the right code is refused", r[0] == "err" and "Too many" in r[1], r)
run("anon", "select public.request_password_reset('staff@staff.adityatraders.in')", fetch=False)
rid3 = one(None, "select max(id) from public.password_resets")
code3 = one("owner", "select public.approve_password_reset(%s)", (rid3,))
run(None, "update public.password_resets set expires_at = now() - interval '1 minute' where id = %s", (rid3,), fetch=False)
r = redeem("staff@staff.adityatraders.in", code3)
ok("an expired code is refused", r[0] == "err", r)
run("anon", "select public.request_password_reset('owner@staff.adityatraders.in')", fetch=False)
rid4 = one(None, "select max(id) from public.password_resets")
e = err("owner", "select public.approve_password_reset(%s)", (rid4,))
ok("an owner cannot approve his own reset; the other owner can", e and "Another owner" in e and len(one("owner2", "select public.approve_password_reset(%s)", (rid4,))) == 6, e)
run("owner", "select public.cancel_password_reset(%s)", (rid4,), fetch=False)
ok("an owner can close a request", one(None, "select status from public.password_resets where id = %s", (rid4,)) == "cancelled")

print("\n-- 3. Freight paid by Aditya Traders or by the party")
buyer = one("owner", "insert into public.parties (name, kind) values ('Mahaveer Wood Traders', 'buyer') returning id")
tr = one("owner", "insert into public.parties (name, kind) values ('Vizag Carriers', 'transporter') returning id")
mill = one("owner", "insert into public.sawmills (name) values ('Sri Lakshmi Saw Mill') returning id")
load = one("owner", "insert into public.loads (load_date, vehicle_no, transporter_id, party_id, truck_stage) values (%s, 'AP05TB2904', %s, %s, 'under_loading') returning id", (TODAY, tr, buyer))
run("owner", "insert into public.load_costs (load_id, cost_type, amount) values (%s, 'Truck Freight', 100000)", (load,), fetch=False)
run("owner", "insert into public.payments (load_id, party_kind, party_id, amount, paid_by) values (%s, 'transporter', %s, 50000, 'us')", (load, tr), fetch=False)
run("owner", "insert into public.payments (load_id, party_kind, party_id, amount, paid_by) values (%s, 'transporter', %s, 50000, 'party')", (load, tr), fetch=False)
ok("freight payments record who paid: ₹50,000 by us, ₹50,000 by the party",
   run("owner", "select paid_by, amount from public.payments where load_id = %s order by paid_by desc", (load,)) == [("us", 50000), ("party", 50000)])
ok("the transporter's balance counts both", run("owner", "select total_due, total_paid from public.v_balances where party_kind = 'transporter'") == [(100000, 100000)])
e = err("owner", "insert into public.payments (load_id, party_kind, party_id, amount, paid_by) values (%s, 'buyer', %s, 1000, 'party')", (load, buyer))
ok("'paid by the party' is only for payments to the transporter", e and "payments_paid_by_transporter" in e, e)
ok("the buyer's balance is not changed by the party's freight payment", one("owner", "select total_paid from public.v_balances where party_kind = 'buyer'") == 0)

print("\n-- 4. Bills: with or without GST")
run("owner", "insert into public.load_billing (load_id, invoice_no, invoice_date, sale_unit, sale_qty, sale_rate, gst_mode, gst_rate) values (%s, 'AT-1', %s, 'CFT', 1000, 450, 'cgst_sgst', 18)", (load, TODAY), fetch=False)
ok("CGST + SGST at 18% on ₹4,50,000 gives ₹81,000 GST", one("owner", "select gst_amount from public.load_billing where load_id = %s", (load,)) == 81000)
ok("the invoice total includes it", one("owner", "select invoice_total from public.v_loads where id = %s", (load,)) == 531000)
run("owner", "update public.load_billing set sale_adjustment = -1000 where load_id = %s", (load,), fetch=False)
ok("changing the bill works the GST out again", one("owner", "select gst_amount from public.load_billing where load_id = %s", (load,)) == 80820)
run("owner", "update public.load_billing set gst_mode = 'igst', gst_rate = 5 where load_id = %s", (load,), fetch=False)
ok("IGST at 5%", one("owner", "select gst_amount from public.load_billing where load_id = %s", (load,)) == 22450)
run("owner", "update public.load_billing set gst_mode = 'none' where load_id = %s", (load,), fetch=False)
ok("without GST: no GST", run("owner", "select gst_amount, gst_rate from public.load_billing where load_id = %s", (load,)) == [(0, None)])
e = err("owner", "update public.load_billing set gst_mode = 'igst', gst_rate = null where load_id = %s", (load,))
ok("with GST needs a slab", e and "gst_rate_needed" in e, e)
run("owner", "update public.load_billing set gst_mode = null, gst_amount = 1234 where load_id = %s", (load,), fetch=False)
ok("older bills keep a typed GST amount", one("owner", "select gst_amount from public.load_billing where load_id = %s", (load,)) == 1234)
print("\n-- 4b. 3.21 (update 025): GST 'Other' as a typed amount, with a reason")
run("owner", "update public.load_billing set gst_mode = 'cgst_sgst', gst_rate = 18, gst_manual = false where load_id = %s", (load,), fetch=False)
e = err("acc", "update public.load_billing set gst_manual = true, gst_amount = 80000 where load_id = %s", (load,))
ok("a typed GST amount needs a reason", e and "gst_manual_rules" in e, e)
run("acc", "update public.load_billing set gst_manual = true, gst_amount = 80000.50, gst_reason = 'Rounding as the CA advised', change_reason = 'GST typed' where load_id = %s", (load,), fetch=False)
ok("a typed GST amount is kept as typed, with no rate", run("owner", "select gst_amount, gst_rate, gst_manual from public.load_billing where load_id = %s", (load,)) == [(80000.50, None, True)])
ok("the taxable value stays the full sale value; invoice total = sale + typed GST", one("owner", "select invoice_total from public.v_loads where id = %s", (load,)) == 449000 + 80000.50)
run("acc", "update public.load_billing set sale_rate = 460 where load_id = %s", (load,), fetch=False)
ok("changing the sale keeps the typed GST (not worked out again)", one("owner", "select gst_amount from public.load_billing where load_id = %s", (load,)) == 80000.50)
ok("the typed GST and its reason are in the bill's history", one("owner", "select count(*) from public.activity where entity = 'load_billing' and changes::text like '%%Rounding as the CA advised%%'") >= 1)
e = err("owner", "update public.load_billing set gst_mode = 'none', gst_manual = true, gst_reason = 'x' where load_id = %s", (load,))
ok("without GST clears the typed amount and reason", e is None and run("owner", "select gst_amount, gst_manual, gst_reason from public.load_billing where load_id = %s", (load,)) == [(0, False, None)], e)
run("owner", "update public.load_billing set gst_mode = 'igst', gst_rate = 18, sale_rate = 450 where load_id = %s", (load,), fetch=False)
ok("back to a percentage: the GST is worked out again", run("owner", "select gst_amount, gst_reason from public.load_billing where load_id = %s", (load,)) == [(80820, None)])
e = err("owner", "update public.load_billing set gst_manual = true, gst_reason = repeat('x', 501) where load_id = %s", (load,))
ok("the reason has a length limit", e and "gst_reason_check" in e, e)
ok("staff never see bills", one("staff", "select count(*) from public.load_billing") == 0)

print("\n-- 5. Sawmills that give GST bills (owner only)")
run("owner", "insert into public.sawmill_tax (sawmill_id, gst_mode, gst_rate) values (%s, 'cgst_sgst', 18)", (mill,), fetch=False)
ok("staff cannot see a sawmill's GST", one("staff", "select count(*) from public.sawmill_tax") == 0)
e = err("staff", "insert into public.sawmill_tax (sawmill_id, gst_mode) values (%s, 'none')", (mill,))
ok("staff cannot set it", denied(e), e)
ok("the accountant can read it", one("acc", "select count(*) from public.sawmill_tax") == 1)
run("owner", "insert into public.load_files (load_id, kind, storage_path) values (%s, 'Driver with truck', 't/d.jpg')", (load,), fetch=False)
alloc = one("owner", "insert into public.load_allocations (load_id, sawmill_id) values (%s, %s) returning id", (load, mill))
line = one("owner", "insert into public.load_lines (load_id, sawmill_id, allocation_id, wood_type, unit, quantity, size_grade) values (%s, %s, %s, 'Country Wood', 'CFT', 100, 'large') returning id", (load, mill, alloc))
run("owner", "insert into public.line_prices (line_id, rate, gst_mode, gst_rate) values (%s, 400, 'cgst_sgst', 18)", (line,), fetch=False)
ok("the item amount is ₹40,000 + ₹7,200 GST", run("owner", "select amount, gst_amount, amount_with_gst from public.v_lines where id = %s", (line,)) == [(40000, 7200, 47200)])
ok("what we owe the sawmill includes the GST", one("owner", "select total_due from public.v_balances where party_kind = 'mill'") == 47200)
ok("staff see the item but no rate, GST or amount", run("staff", "select quantity, rate, gst_amount, amount_with_gst from public.v_lines where id = %s", (line,)) == [(100, None, None, None)])
run("owner", "update public.line_prices set gst_mode = 'none', gst_rate = null where line_id = %s", (line,), fetch=False)
ok("an item without GST: ₹40,000", one("owner", "select amount_with_gst from public.v_lines where id = %s", (line,)) == 40000)

print("\n-- 6. The mill day book")
sA = one("supA", "insert into public.mill_suppliers (unit_id, name, place) values (%s, 'Ramana', 'Anakapalli') returning id", (A,))
ok("Suresh adds a wood supplier to his mill", sA is not None)
ok("Ramu does not see Sabbavaram's suppliers", one("supB", "select count(*) from public.mill_suppliers") == 0)
e = err("supA", "insert into public.mill_production (unit_id, day, item, qty) values (%s, %s, 'Planks', 10)", (A, TODAY - dt.timedelta(days=10)))
ok("mill staff cannot fill a day too far back (3.19: up to 7 days, unsaved)", e and "too far back" in e, e)
e = err("supA", "insert into public.mill_days (unit_id, day) values (%s, %s)", (A, TODAY))
ok("the day cannot be closed with parts missing (and says which)", e and "production" in e and "incoming loads" in e and "cash book" in e, e)
run("supA", "insert into public.mill_production (unit_id, day, item, qty) values (%s, %s, 'Planks 3×2', 42.5)", (A, TODAY), fetch=False)
run("supA", "insert into public.mill_incoming (unit_id, day, vehicle_no, supplier_id, wood, qty, qty_unit, rate) values (%s, %s, 'AP39X1234', %s, 'Mango', 5380, 'Kg', 6.5)", (A, TODAY, sA), fetch=False)
ok("incoming wood: 5,380 kg × ₹6.50 = ₹34,970", one("supA", "select amount from public.mill_incoming") == 34970)
run("supA", "insert into public.mill_outgoing (unit_id, day, item, qty, qty_unit, buyer, amount_received) values (%s, %s, 'Firewood', 2, 'Tons', 'Village', 4000)", (A, TODAY), fetch=False)
run("supA", "insert into public.mill_cash (unit_id, day, direction, amount, category, description) values (%s, %s, 'in', 1000, 'From owner', 'Sent by Bharat')", (A, TODAY), fetch=False)
run("supA", "insert into public.mill_cash (unit_id, day, direction, amount, category, description) values (%s, %s, 'out', 500, 'Expense', 'Diesel 5 L')", (A, TODAY), fetch=False)
run("supA", "insert into public.mill_cash (unit_id, day, direction, amount, category, supplier_id, description) values (%s, %s, 'out', 2000, 'Advance', %s, 'Meals')", (A, TODAY, sA), fetch=False)
run("supA", "insert into public.mill_cash (unit_id, day, direction, amount, category, supplier_id, by_owner, description) values (%s, %s, 'out', 10000, 'Advance', %s, true, 'Van and men (paid by owner)')", (A, TODAY, sA), fetch=False)
e = err("supA", "insert into public.mill_cash (unit_id, day, direction, amount, category, by_owner) values (%s, %s, 'in', 10, 'Other', true)", (A, TODAY))
ok("'paid by the owner' is only for advances to a supplier", e and "check" in e.lower(), e)
book = run("supA", "select source, direction, amount, category, by_owner from public.v_mill_cash order by direction, amount")
ok("the cash book lists the cash entries and the sale money", book == [("cash", "in", 1000, "From owner", False), ("sale", "in", 4000, "Sale", False),
   ("cash", "out", 500, "Expense", False), ("cash", "out", 2000, "Advance", False), ("cash", "out", 10000, "Advance", True)], book)
cash = one("supA", "select sum(case when direction = 'in' then amount else -amount end) filter (where not by_owner) from public.v_mill_cash")
ok("cash in hand: 1,000 + 4,000 − 500 − 2,000 = ₹2,500 (the owner's direct advance is left out)", cash == 2500, cash)
ok("with every part done (Paparao marked, production, incoming, outgoing, cash) the day closes",
   one("supA", "insert into public.mill_days (unit_id, day, note) values (%s, %s, 'Went to Anakapalli for wood') returning id", (A, TODAY)) is not None)
e = err("supB", "insert into public.mill_days (unit_id, day, prod_none, in_none, out_none, cash_none) values (%s, %s, true, true, true, true)", (B, TODAY))
ok("Ramu's day needs his worker's attendance", e and "attendance" in e, e)
run("supB", "insert into public.mill_labour (unit_id, day, men, work, amount) values (%s, %s, 5, 'Loading', 2500)", (B, TODAY), fetch=False)
run("supB", "insert into public.mill_attendance (worker_id, day, mark) values (%s, %s, 'half')", (wB, TODAY), fetch=False)
ok("'No data' for the other parts closes Ramu's day", one("supB", "insert into public.mill_days (unit_id, day, prod_none, in_none, out_none, cash_none) values (%s, %s, true, true, true, true) returning id", (B, TODAY)) is not None)
ok("a holiday closes with nothing else filled", one("owner", "insert into public.mill_days (unit_id, day, holiday) values (%s, %s, true) returning id", (B, YDAY)) is not None)
ok("Ramu sees only his mill's days and labour", one("supB", "select count(*) from public.mill_days") == 2 and one("supB", "select count(*) from public.mill_production") == 0)
ok("loads staff see none of the mill book", sum(one("staff", f"select count(*) from public.{t}") for t in ["mill_days", "mill_production", "mill_incoming", "mill_outgoing", "mill_cash", "mill_labour", "mill_suppliers"]) == 0)
ok("the owner sees both mills' days", one("owner", "select count(*) from public.mill_days") == 3)
xid = one("supA", "select id from public.mill_production")
ok("Suresh corrects today's production; it is kept in the history", run("supA", "update public.mill_production set qty = 44 where id = %s returning qty", (xid,)) == [(44,)]
   and one("owner", "select count(*) from public.mill_history where entity = 'mill_production' and action = 'update'") == 1)
run(None, "update public.mill_production set day = %s where id = %s", (TODAY - dt.timedelta(days=10), xid), fetch=False)
e = err("supA", "update public.mill_production set qty = 50 where id = %s", (xid,))
ok("a day too far back: only the owner corrects it", e and "too far back" in e, e)
ok("the owner can", run("owner", "update public.mill_production set qty = 50 where id = %s returning qty", (xid,)) == [(50,)])
e = err("supB", "delete from public.mill_cash")
ok("Ramu cannot remove Sabbavaram's cash entries", e is None and one("owner", "select count(*) from public.mill_cash") == 4)
e = err("staff", "insert into public.mill_production (unit_id, day, item, qty) values (%s, %s, 'x', 1)", (A, TODAY))
ok("loads staff cannot write a mill book", denied(e), e)

print("\n-- 3.18.1 (022): a Mill staff login is always one mill only")
run(None, "update public.profiles set perm_finance=true, perm_plan=true, perm_expenses=true, perm_rates=true, perm_people=true where id=%s", (U["supA"],), fetch=False)
ok("money, planning and logins boxes are cleared when a Mill staff profile is saved", run(None, "select perm_finance or perm_plan or perm_expenses or perm_rates or perm_people, perm_mill, perm_mill_att from public.profiles where id=%s", (U["supA"],)) == [(False, True, True)])
conn.execute("alter table public.profiles disable trigger profiles_mill_perms")   # as if an older row had them
run(None, "update public.profiles set perm_finance=true, perm_plan=true, perm_expenses=true, perm_people=true where id=%s", (U["supA"],), fetch=False)
conn.execute("alter table public.profiles enable trigger profiles_mill_perms")
ok("...and even if a Mill staff row had them, the database ignores them: not office, no finance, no people", one("supA", "select public.v2_office() or public.has_perm('finance') or public.has_perm('people') or public.has_perm('plan')") is False)
ok("...he still has his Mill permissions", one("supA", "select public.has_perm('mill') and public.has_perm('mill_att')") is True)
ok("...he still sees only his own mill (not the other mill, no bills, no payments, no other profiles' money)", run("supA", "select name from public.mill_units") == [("Sabbavaram Mill",)]
   and one("supA", "select count(*) from public.load_billing") == 0 and one("supA", "select count(*) from public.payments") == 0 and one("supA", "select count(*) from public.v_balances") == 0)
e = err("supA", "update public.profiles set role='owner' where id=%s", (U["supA"],))
ok("...and cannot change logins (not even his own role)", e is not None or run(None, "select role from public.profiles where id=%s", (U["supA"],)) == [("mill",)], e)
run(None, "update public.profiles set perm_finance=false, perm_plan=false, perm_expenses=false, perm_people=false where id=%s", (U["supA"],), fetch=False)
role_staff = run(None, "update public.profiles set role='staff', perm_finance=true where id=%s returning perm_finance", (U["nounit"],))
ok("a Loads login keeps its money box (only Mill staff are limited)", role_staff == [(True,)])
run(None, "update public.profiles set role='mill' where id=%s", (U["nounit"],), fetch=False)
ok("turning that login into Mill staff clears the money box", run(None, "select perm_finance from public.profiles where id=%s", (U["nounit"],)) == [(False,)])

print(f"\n{sum(results)} passed, {len(results) - sum(results)} failed")
sys.exit(0 if all(results) else 1)
