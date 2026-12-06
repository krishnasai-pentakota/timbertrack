"""Database tests for app 3.19 (migration 023): the mill book like the paper register, and the mill's profit and loss.
- mill staff fill or correct an earlier day that is not saved, up to 'mill_days_back' days (owner setting, 7 to start);
  a saved day stays locked except today; the owner reopens; the one who marked a holiday can undo it within the window;
- vehicle trips and mill expenses keep the today-only rule;
- production quantity is optional, with size and length × pieces lines (no formula);
- NMR: men and women with a rate per head (paper: women 1 × 350 + men 6 × 600 = 3,950);
- expenditure: item, quantity and unit on cash out; permit numbers on loads; outgoing sale rate → sale value;
- stock value (profit after stock): owner and accountant only."""
import datetime as dt
import json, os, sys
import psycopg
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from config import DSN, reset_db
reset_db()

U = {"owner": "f1000000-0000-0000-0000-000000000001", "acc": "f1000000-0000-0000-0000-000000000002",
     "mani": "f1000000-0000-0000-0000-000000000003", "ramu": "f1000000-0000-0000-0000-000000000004",
     "keeper": "f1000000-0000-0000-0000-000000000005", "staff": "f1000000-0000-0000-0000-000000000006",
     "freight": "f1000000-0000-0000-0000-000000000007"}
results = []
conn = psycopg.connect(DSN, autocommit=True)


def ok(name, cond, detail=""):
    results.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  [{detail}]"), flush=True)


def run(who, sql, params=None, fetch=True):
    with conn.cursor() as c:
        if who:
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
    run(None, "insert into auth.users (instance_id, id, aud, role, email) values ('00000000-0000-0000-0000-000000000000', %s, 'authenticated', 'authenticated', %s)", (uid, f"{k}@staff.adityatraders.in"), fetch=False)
run(None, "update public.profiles set active=true, role='owner', full_name='Aditya' where id=%s", (U["owner"],), fetch=False)
run(None, "update public.profiles set active=true, role='accountant', perm_finance=true, full_name='Accountant' where id=%s", (U["acc"],), fetch=False)
run(None, "update public.profiles set active=true, role='freight', perm_expenses=true, full_name='Bharat Sanjay' where id=%s", (U["freight"],), fetch=False)
run(None, "update public.profiles set active=true, role='staff', full_name='Balu' where id=%s", (U["staff"],), fetch=False)
run(None, "update public.profiles set active=true, role='mill', full_name='Keeper' where id=%s", (U["keeper"],), fetch=False)
A = one("owner", "insert into public.mill_units (name) values ('Sabbavaram Mill') returning id")
B = one("owner", "insert into public.mill_units (name) values ('Ramachandrapuram Mill') returning id")
# Mani: Mill staff for Sabbavaram, with every box ticked (as on the first day); 022 clears the money boxes
run(None, "update public.profiles set active=true, role='mill', perm_mill=true, perm_mill_att=true, perm_plan=true, perm_finance=true, perm_expenses=true, perm_rates=true, perm_people=true, full_name='Mani', mill_unit_id=%s where id=%s", (A, U["mani"]), fetch=False)
run(None, "update public.profiles set active=true, role='mill', perm_mill=true, perm_mill_att=true, full_name='Ramu', mill_unit_id=%s where id=%s", (B, U["ramu"]), fetch=False)
T = one(None, "select public.v2_today()")
D = lambda n: T - dt.timedelta(days=n)

print("\n-- 0. 3.18.1 (022) is in: a Mill staff login never gets the money boxes")
ok("Mani's money boxes are cleared when his profile is saved", one(None, "select perm_finance or perm_plan or perm_rates or perm_people or perm_expenses from public.profiles where id=%s", (U["mani"],)) is False)
ok("Mani sees only Sabbavaram", run("mani", "select name from public.mill_units") == [("Sabbavaram Mill",)])

print("\n-- 1. Earlier days that are not saved: mill staff can fill them (up to 7 days back)")
ok("the setting starts at 7 days", one("mani", "select value from public.app_settings where key = 'mill_days_back'") == 7)
w = {n: one("mani", "insert into public.mill_workers (unit_id, name, daily_wage, ot_amount, grp) values (%s, %s, %s, 200, %s) returning id", (A, n, wage, g))
     for n, wage, g in [("Madhava", 1000, "Saw"), ("Paparao", 700, "Saw"), ("Trinadh", 1000, "Loading"), ("Gowri", 350, "Loading")]}
ok("workers can carry a pay-sheet group", one("mani", "select count(*) from public.mill_workers where grp is not null") == 4)
SAT = D(1)
ok("Mani marks Saturday's attendance (yesterday, not saved)", one("mani", "insert into public.mill_attendance (worker_id, day, mark) values (%s, %s, 'present') returning id", (w["Madhava"], SAT)) is not None)
p1 = one("mani", "insert into public.mill_production (unit_id, day, item, size, lengths, qty, qty_unit) values (%s, %s, 'Palaks', '2×2', %s, 38.806, 'CFT') returning id",
         (A, SAT, json.dumps([{"d": "6 ft", "pcs": 70}, {"d": "7 ft", "pcs": 67}, {"d": "8 ft", "pcs": 60}])))
ok("…and Saturday's production as on the paper: 2×2, 6 ft 70, 7 ft 67, 8 ft 60, CFT as written (38.806)", p1 is not None
   and float(one("mani", "select qty from public.mill_production where id=%s", (p1,))) == 38.806)
p2 = one("mani", "insert into public.mill_production (unit_id, day, item) values (%s, %s, 'Palaks') returning id", (A, D(6)))
ok("production without CFT yet (30/11 'palaks') is accepted", p2 is not None and one("mani", "select qty from public.mill_production where id=%s", (p2,)) is None)
e = err("mani", "insert into public.mill_production (unit_id, day, item, qty) values (%s, %s, 'Palaks', 0)", (A, SAT))
ok("a quantity, when given, must be more than 0", e and "check" in e.lower(), e)
e = err("mani", "insert into public.mill_production (unit_id, day, item, lengths) values (%s, %s, 'X', '{\"d\": 1}')", (A, SAT))
ok("length lines must be a list", e and "check" in e.lower(), e)
ok("7 days back is still open", one("mani", "insert into public.mill_production (unit_id, day, item, qty) values (%s, %s, 'Logs', 1) returning id", (A, D(7))) is not None)
e = err("mani", "insert into public.mill_production (unit_id, day, item, qty) values (%s, %s, 'Logs', 1)", (A, D(8)))
ok("8 days back is not (ask the owner)", e and "too far back" in e, e)
e = err("mani", "insert into public.mill_production (unit_id, day, item, qty) values (%s, %s, 'Logs', 1)", (A, T + dt.timedelta(days=1)))
ok("a day that has not come cannot be filled", e and "not come" in e, e)
ok("the owner fills a day far back", one("owner", "insert into public.mill_production (unit_id, day, item, qty) values (%s, %s, 'Logs', 2) returning id", (A, D(20))) is not None)

print("\n-- 2. Saving the day locks it; today stays open; the owner reopens")
e = err("mani", "insert into public.mill_days (unit_id, day, in_none, out_none, cash_none) values (%s, %s, true, true, true)", (A, SAT))
ok("Saturday cannot be saved while workers are unmarked", e and "attendance" in e, e)
for n in ["Paparao", "Trinadh", "Gowri"]:
    run("mani", "insert into public.mill_attendance (worker_id, day, mark) values (%s, %s, 'absent')", (w[n], SAT), fetch=False)
satd = one("mani", "insert into public.mill_days (unit_id, day, in_none, out_none, cash_none) values (%s, %s, true, true, true) returning id", (A, SAT))
ok("Mani saves Saturday (No data for loads and cash)", satd is not None)
e = err("mani", "update public.mill_production set qty = 40 where id=%s", (p1,))
ok("a saved earlier day is locked for Mani", e and "saved" in e and "reopen" in e, e)
e = err("mani", "insert into public.mill_cash (unit_id, day, direction, amount, category) values (%s, %s, 'out', 100, 'Expense')", (A, SAT))
ok("nothing can be added to it either", e and "saved" in e, e)
e = err("mani", "delete from public.mill_days where id=%s", (satd,))
ok("Mani cannot reopen a saved earlier day", e and "Only the owner" in e, e)
ok("the owner reopens it", one("owner", "with d as (delete from public.mill_days where id=%s returning 1) select count(*) from d", (satd,)) == 1)
ok("then Mani can correct it", float(one("mani", "update public.mill_production set qty = 38.03 where id=%s returning qty", (p1,)) or 0) == 38.03)
ok("the correction is in the history", one("owner", "select count(*) from public.mill_history where entity='mill_production' and entity_id=%s and action='update'", (p1,)) == 1)
e = err("mani", "update public.mill_production set day=%s where id=%s", (D(2), p1))
ok("an entry cannot be moved to another day", e and "cannot be changed" in e, e)
# today: saved, still open for corrections (as before)
for n in w: run("mani", "insert into public.mill_attendance (worker_id, day, mark) values (%s, %s, 'present')", (w[n], T), fetch=False)
td = one("mani", "insert into public.mill_days (unit_id, day, prod_none, in_none, out_none, cash_none) values (%s, %s, true, true, true, true) returning id", (A, T))
ok("today is saved and can still be corrected", td is not None and run("mani", "update public.mill_days set note='Went for blades' where id=%s returning note", (td,)) == [("Went for blades",)])
ok("Mani can reopen his own save of today", one("mani", "with d as (delete from public.mill_days where id=%s returning 1) select count(*) from d", (td,)) == 1)
hol = one("mani", "insert into public.mill_days (unit_id, day, holiday) values (%s, %s, true) returning id", (A, D(3)))
ok("Mani marks an earlier day a holiday (the mill was off: 'Not working day')", hol is not None)
ok("…and can undo his own holiday within the 7 days", one("mani", "with d as (delete from public.mill_days where id=%s returning 1) select count(*) from d", (hol,)) == 1)
hol2 = one("owner", "insert into public.mill_days (unit_id, day, holiday) values (%s, %s, true) returning id", (A, D(4)))
ok("…but not a holiday the owner saved", one("mani", "with d as (delete from public.mill_days where id=%s returning 1) select count(*) from d", (hol2,)) == 0
   and one("owner", "select count(*) from public.mill_days where id=%s", (hol2,)) == 1)
run("owner", "update public.app_settings set value = 0 where key = 'mill_days_back'", fetch=False)
e = err("mani", "insert into public.mill_production (unit_id, day, item, qty) values (%s, %s, 'Logs', 1)", (A, D(2)))
ok("the owner sets 0 days: back to today only", e and "too far back" in e, e)
e = err("mani", "update public.app_settings set value = 31 where key = 'mill_days_back'")
ok("Mani cannot change the setting", e is None and one(None, "select value from public.app_settings where key = 'mill_days_back'") == 0, e)
run("owner", "update public.app_settings set value = 7 where key = 'mill_days_back'", fetch=False)
e = err("ramu", "insert into public.mill_production (unit_id, day, item, qty) values (%s, %s, 'Logs', 1)", (A, D(2)))
ok("Ramu still cannot write Sabbavaram's book", denied(e), e)

print("\n-- 3. Vehicle trips and mill expenses keep the today-only rule")
v1 = one("owner", "insert into public.vehicles (vehicle_no, keeper_id, unit_id) values ('AP39TV1111', %s, %s) returning id", (U["keeper"], A))
e = err("keeper", "insert into public.vehicle_runs (vehicle_id, day, to_place) values (%s, %s, 'Anakapalli')", (v1, D(1)))
ok("a vehicle keeper still cannot add yesterday's trip", e and "only fill in today" in e, e)
e = err("mani", "insert into public.mill_expenses (day, kind, unit_id, item, amount) values (%s, 'mill', %s, 'Rope', 100)", (D(1), A))
ok("a mill expense (Expenses page) for yesterday is still refused", e and "only fill in today" in e, e)

print("\n-- 4. NMR, expenditure, permits, sale rate (the paper week 29 Nov – 5 Dec)")
WED = D(2)
l1 = one("mani", "insert into public.mill_labour (unit_id, day, men, women, rate_men, rate_women, amount, work) values (%s, %s, 6, 1, 600, 350, 3950, 'Loading') returning amount", (A, WED))
ok("NMR: men 6 × 600 + women 1 × 350 = ₹3,950", l1 == 3950, l1)
e = err("mani", "insert into public.mill_labour (unit_id, day, men, women, rate_men, rate_women, amount) values (%s, %s, 6, 1, 600, 350, 4000)", (A, WED))
ok("with rates, the amount must be men × rate + women × rate", e and "rate_amount" in e, e)
e = err("mani", "insert into public.mill_labour (unit_id, day, men, women) values (%s, %s, 0, 0)", (A, WED))
ok("at least one man or woman", e and "someone" in e, e)
ok("women only is fine", one("mani", "insert into public.mill_labour (unit_id, day, men, women, amount) values (%s, %s, 0, 2, 700) returning id", (A, WED)) is not None)
for day, item, qty, unit, amt in [(D(6), "Rope", 1, "Nos", 100), (D(5), "Diesel", 10, "L", 1000), (D(5), "Petrol", 3, "L", 360), (D(5), "Engine oil", 2, "L", 230),
                                  (D(3), "Food", None, None, 200), (D(3), "Xerox", None, None, 20), (D(3), "Labour food", None, None, 700), (D(2), "Waste oil", 20, "L", 800)]:
    run("mani", "insert into public.mill_cash (unit_id, day, direction, amount, category, item, qty, qty_unit) values (%s, %s, 'out', %s, 'Expense', %s, %s, %s)", (A, day, amt, item, qty, unit), fetch=False)
ok("expenditure as on the paper: 8 items = ₹3,410", one("mani", "select sum(amount) from public.mill_cash where category='Expense'") == 3410)
ok("…with quantity and unit (Diesel 10 L)", run("mani", "select item, qty, qty_unit from public.v_mill_cash where item='Diesel'") == [("Diesel", 10, "L")])
e = err("mani", "insert into public.mill_cash (unit_id, day, direction, amount, category, item, qty) values (%s, %s, 'out', 10, 'Expense', 'Rope', 0)", (A, D(2)))
ok("an expense quantity, when given, is more than 0", e and "check" in e.lower(), e)
ok("Tea is its own category", one("mani", "insert into public.mill_cash (unit_id, day, direction, amount, category) values (%s, %s, 'out', 500, 'Tea') returning id", (A, D(2))) is not None)
inc = one("mani", "insert into public.mill_incoming (unit_id, day, vehicle_no, from_name, wood, qty, qty_unit, permit_no) values (%s, %s, 'AP39QR9862', 'Tonam', 'Mango', 5380, 'Kg', 'TP 1234') returning permit_no", (A, D(6)))
ok("incoming load with a permit / bill number", inc == "TP 1234")
o1 = one("mani", "insert into public.mill_outgoing (unit_id, day, vehicle_no, item, qty, qty_unit, rate, permit_no) values (%s, %s, 'OD10AD2208', 'Palaks', 148.304, 'CFT', 1200, 'B-77') returning sale_value", (A, D(5)))
ok("outgoing load with a sale rate: 148.304 CFT × ₹1,200 = ₹1,77,964.80", float(o1) == 177964.8, o1)
ok("without a rate there is no sale value (not guessed)", one("mani", "insert into public.mill_outgoing (unit_id, day, item, qty, qty_unit) values (%s, %s, 'Firewood', 18, 'Tons') returning sale_value", (A, D(3))) is None)
ok("the cash book view still adds sale money", one("mani", "insert into public.mill_outgoing (unit_id, day, item, qty, qty_unit, amount_received) values (%s, %s, 'Sawdust', 1, 'Tons', 1500) returning id", (A, D(2))) is not None
   and one("mani", "select count(*) from public.v_mill_cash where source='sale'") == 1)

print("\n-- 5. Stock value for the profit after stock: owner and accountant only")
s1 = one("owner", "insert into public.mill_stock (unit_id, day, value, note) values (%s, %s, 250000, 'Logs and palaks in the yard') returning id", (A, D(7)))
ok("the owner records the yard's stock value", s1 is not None)
ok("the accountant records one too", one("acc", "insert into public.mill_stock (unit_id, day, value) values (%s, %s, 180000) returning id", (A, D(0))) is not None)
ok("Mani does not see stock values", one("mani", "select count(*) from public.mill_stock") == 0)
e = err("mani", "insert into public.mill_stock (unit_id, day, value) values (%s, %s, 1)", (A, D(1)))
ok("Mani cannot add one", denied(e), e)
ok("the freight operator does not see them", one("freight", "select count(*) from public.mill_stock") == 0 and denied(err("freight", "insert into public.mill_stock (unit_id, day, value) values (%s, %s, 1)", (A, D(3)))))
ok("loads staff do not see them", one("staff", "select count(*) from public.mill_stock") == 0)
e = err("owner", "insert into public.mill_stock (unit_id, day, value) values (%s, %s, 5)", (A, D(7)))
ok("one stock value per mill per day", e and "duplicate" in e, e)
ok("a change is stamped and kept in the history", run("acc", "update public.mill_stock set value = 260000 where id=%s returning updated_by::text", (s1,)) == [(U["acc"],)]
   and one("owner", "select count(*) from public.mill_history where entity='mill_stock'") == 1)

print(f"\n{sum(results)} / {len(results)} passed")
sys.exit(0 if all(results) else 1)
