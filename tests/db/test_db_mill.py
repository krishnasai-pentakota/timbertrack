"""Database tests for the Mill side (migration 019, app 3.16).
Rules (Krishna and the owner, 3-4 Dec 2026):
- our own mills (units), their workers and the supervisor's attendance sheet: the supervisor (perm_mill_att)
  marks today only; the owner corrects any day; nobody else sees the sheet;
- vehicles: the owner adds them and names one keeper; the keeper enters today's trips and the money given to the driver;
  vehicle fuel is entered by the owner only;
- mill expenses: mill staff (perm_mill) enter today's expenses and see only their own; the office sees all and can enter
  any day (monthly expenses); the owner can change anything;
- every change or removal is kept in mill_history (owner only)."""
import datetime as dt
import json, os, sys
import psycopg
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from config import DSN, reset_db
reset_db()

U = {"owner": "d0000000-0000-0000-0000-000000000001", "acc": "d0000000-0000-0000-0000-000000000002",
     "staff": "d0000000-0000-0000-0000-000000000003", "sup": "d0000000-0000-0000-0000-000000000004",
     "vanboy": "d0000000-0000-0000-0000-000000000005", "stranger": "d0000000-0000-0000-0000-000000000006"}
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
    run(None, "insert into auth.users (instance_id, id, aud, role, email) values ('00000000-0000-0000-0000-000000000000', %s, 'authenticated', 'authenticated', %s)", (uid, f"{k}@test.local"), fetch=False)
run(None, "update public.profiles set active=true, role='owner', full_name='Owner' where id=%s", (U["owner"],), fetch=False)
run(None, "update public.profiles set active=true, role='accountant', full_name='Accountant', perm_finance=true where id=%s", (U["acc"],), fetch=False)
run(None, "update public.profiles set active=true, role='staff', full_name='Ravi' where id=%s", (U["staff"],), fetch=False)

TODAY = one(None, "select public.v2_today()")
Y = TODAY - dt.timedelta(days=1)

# ---------------------------------------------------------------- logins and permissions
e = err("owner", "update public.profiles set role='mill', full_name='Kittu', perm_mill=true, perm_mill_att=true, active=true where id=%s", (U["sup"],))
ok("the owner makes a Mill staff login with Mill entries and the attendance sheet", e is None and run("owner", "select role, perm_mill, perm_mill_att from public.profiles where id=%s", (U["sup"],))[0] == ("mill", True, True), e)
run("owner", "update public.profiles set role='mill', full_name='Van boy', perm_mill=true, active=true where id=%s", (U["vanboy"],), fetch=False)
ok("has_perm knows the two new permissions", one("sup", "select public.has_perm('mill') and public.has_perm('mill_att')") is True
   and one("vanboy", "select public.has_perm('mill_att')") is False and one("staff", "select public.has_perm('mill')") is False)
ok("older permissions unchanged", one("acc", "select public.has_perm('finance')") is True and one("acc", "select public.has_perm('mill')") is False)
e = err("owner", "update public.profiles set role='boss' where id=%s", (U["staff"],))
ok("roles are still a fixed list", e and "check" in e.lower(), e)
n = one("staff", "with u as (update public.profiles set perm_mill=true where id=%s returning 1) select count(*) from u", (U["staff"],))
ok("staff cannot give themselves a mill permission", n == 0 and one(None, "select perm_mill from public.profiles where id=%s", (U["staff"],)) is False, n)

# ---------------------------------------------------------------- mill units and workers
u1 = one("owner", "insert into public.mill_units (name, place) values ('RBM Mill', 'Rajanagaram') returning id")
ok("the owner adds our mill", u1 is not None)
e = err("sup", "insert into public.mill_units (name) values ('Second mill')")
ok("only the owner adds mills", denied(e), e)
e = err("owner", "insert into public.mill_units (name) values ('  rbm mill ')")
ok("mill names are unique (case and spaces ignored)", e and "duplicate key" in e, e)
run("owner", "update public.profiles set mill_unit_id=%s where id=%s", (u1, U["sup"]), fetch=False)   # 3.18: a mill login keeps one mill's book
ok("3.18: the mill's own people and the owner see the mill; loads staff do not", one("staff", "select count(*) from public.mill_units") == 0
   and one("sup", "select count(*) from public.mill_units") == 1 and one("owner", "select count(*) from public.mill_units") == 1)
w1 = one("sup", "insert into public.mill_workers (unit_id, name, work) values (%s, 'Ramu', 'Sawyer') returning id", (u1,))
w2 = one("sup", "insert into public.mill_workers (unit_id, name) values (%s, 'Lakshmi') returning id", (u1,))
ok("the supervisor adds workers", w1 and w2)
e = err("sup", "insert into public.mill_workers (unit_id, name) values (%s, 'ramu ')", (u1,))
ok("a worker's name is unique in a mill", e and "duplicate key" in e, e)
e = err("staff", "insert into public.mill_workers (unit_id, name) values (%s, 'X')", (u1,))
ok("loads staff cannot add mill workers", denied(e), e)
ok("only the supervisor and owner see the workers", one("staff", "select count(*) from public.mill_workers") == 0 and one("acc", "select count(*) from public.mill_workers") == 0
   and one("vanboy", "select count(*) from public.mill_workers") == 0 and one("owner", "select count(*) from public.mill_workers") == 2)

# ---------------------------------------------------------------- supervisor's attendance sheet
m1 = one("sup", "insert into public.mill_attendance (worker_id, day, mark, overtime, created_by) values (%s, %s, 'present', true, %s) returning id", (w1, TODAY, U["owner"]))
ok("the supervisor marks a worker present with overtime for today", m1 is not None)
ok("who marked it is the supervisor (cannot be faked)", one("owner", "select created_by::text from public.mill_attendance where id=%s", (m1,)) == U["sup"])
e = err("sup", "insert into public.mill_attendance (worker_id, day, mark) values (%s, %s, 'present')", (w1, TODAY))
ok("one mark per worker per day", e and "duplicate key" in e, e)
FAR = TODAY - dt.timedelta(days=10)   # 3.19: earlier unsaved days up to 7 days back are open to mill staff; older ones are not
e = err("sup", "insert into public.mill_attendance (worker_id, day, mark) values (%s, %s, 'absent')", (w2, FAR))
ok("the supervisor cannot fill in a day too far back", e and "too far back" in e, e)
e = err("sup", "insert into public.mill_attendance (worker_id, day, mark) values (%s, %s, 'late')", (w2, TODAY))
ok("only present, half day or absent", e and "check" in e.lower(), e)
m2 = one("sup", "insert into public.mill_attendance (worker_id, day, mark, note) values (%s, %s, 'absent', 'Village function') returning id", (w2, TODAY))
before = one("owner", "select marked_at from public.mill_attendance where id=%s", (m2,))
ok("the supervisor changes today's mark (absent to half day)", one("sup", "with u as (update public.mill_attendance set mark='half', note='Came after lunch' where id=%s returning 1) select count(*) from u", (m2,)) == 1)
ok("changing the mark moves the marked time", one("owner", "select marked_at >= %s from public.mill_attendance where id=%s", (before, m2)) is True)
h = run("owner", "select action, old_row->>'mark', new_row->>'mark', actor::text from public.mill_history where entity='mill_attendance' and entity_id=%s", (m2,))
ok("the change is in the history with who made it", h == [("update", "absent", "half", U["sup"])], h)
my = one(None, "insert into public.mill_attendance (worker_id, day, mark) values (%s, %s, 'present') returning id", (w2, FAR))
e = err("sup", "update public.mill_attendance set mark='absent' where id=%s", (my,))
ok("the supervisor cannot change a day too far back", e and "too far back" in e, e)
e = err("sup", "delete from public.mill_attendance where id=%s", (my,))
ok("the supervisor cannot clear a day too far back", e and "too far back" in e, e)
e = err("sup", "update public.mill_attendance set day=%s where id=%s", (Y, m1))
ok("a mark cannot be moved to another day", e and "cannot be changed" in e, e)
ok("the owner corrects an earlier day", one("owner", "with u as (update public.mill_attendance set mark='half', overtime=true where id=%s returning 1) select count(*) from u", (my,)) == 1
   and one("owner", "select actor::text from public.mill_history where entity_id=%s and entity='mill_attendance' order by id desc limit 1", (my,)) == U["owner"])
ok("the owner fills in a missed earlier day", one("owner", "insert into public.mill_attendance (worker_id, day, mark) values (%s, %s, 'absent') returning id", (w1, FAR)) is not None)
ok("nobody else sees the sheet (loads staff, accountant, van boy)", one("staff", "select count(*) from public.mill_attendance") == 0 and one("acc", "select count(*) from public.mill_attendance") == 0
   and one("vanboy", "select count(*) from public.mill_attendance") == 0 and one("sup", "select count(*) from public.mill_attendance") == 4)
e = err("owner", "delete from public.mill_workers where id=%s", (w1,))
ok("a worker with marks cannot be deleted (set Not working instead)", e and "foreign key" in e, e)
ok("the supervisor sets a worker as not working", one("sup", "with u as (update public.mill_workers set active=false where id=%s returning updated_by::text) select * from u", (w2,)) == U["sup"])

# ---------------------------------------------------------------- vehicles and trips
v1 = one("owner", "insert into public.vehicles (vehicle_no, kind, unit_id, keeper_id) values ('ap 39 tv-1234', 'van', %s, %s) returning id", (u1, U["vanboy"]))
ok("the owner adds the van with its keeper; the number is stored in capitals without spaces", one("owner", "select vehicle_no from public.vehicles where id=%s", (v1,)) == "AP39TV1234")
v2 = one("owner", "insert into public.vehicles (vehicle_no, kind, status) values ('AP05TU7777', 'lorry', 'repair') returning id")
e = err("owner", "insert into public.vehicles (vehicle_no) values ('AP 39 TV 1234')")
ok("a vehicle number is entered once", e and "duplicate key" in e, e)
e = err("acc", "insert into public.vehicles (vehicle_no) values ('AP01XX0001')")
ok("only the owner adds vehicles", denied(e), e)
e = err("owner", "insert into public.vehicles (vehicle_no, kind) values ('AP01XX0002', 'bus')")
ok("vehicle kinds: van, lorry, other", e and "check" in e.lower(), e)
ok("the keeper sees only his vehicle; the office sees all; others none",
   run("vanboy", "select vehicle_no from public.vehicles") == [("AP39TV1234",)] and one("acc", "select count(*) from public.vehicles") == 2
   and one("staff", "select count(*) from public.vehicles") == 0 and one("sup", "select count(*) from public.vehicles") == 0)
r1 = one("vanboy", "insert into public.vehicle_runs (vehicle_id, day, from_place, to_place, purpose, km_start, km_end) values (%s, %s, 'RBM Mill', 'Rajahmundry', 'Planks to a buyer', 10500, 10562) returning id", (v1, TODAY))
ok("the keeper adds today's trip", r1 is not None)
e = err("vanboy", "insert into public.vehicle_runs (vehicle_id, day, to_place) values (%s, %s, 'X')", (v1, Y))
ok("the keeper cannot add an earlier day's trip", e and "only fill in today" in e, e)
e = err("vanboy", "insert into public.vehicle_runs (vehicle_id, day, to_place) values (%s, %s, 'X')", (v2, TODAY))
ok("the keeper cannot add trips for another vehicle", denied(e), e)
e = err("vanboy", "insert into public.vehicle_runs (vehicle_id, day, to_place, km_start, km_end) values (%s, %s, 'X', 100, 90)", (v1, TODAY))
ok("closing km cannot be less than opening km", e and "check" in e.lower(), e)
e = err("vanboy", "insert into public.vehicle_runs (vehicle_id, day, to_place) values (%s, %s, '  ')", (v1, TODAY))
ok("where it went is required", e and "check" in e.lower(), e)
ok("the keeper corrects today's trip; the change is kept", one("vanboy", "with u as (update public.vehicle_runs set km_end=10580 where id=%s returning 1) select count(*) from u", (r1,)) == 1
   and one("owner", "select old_row->>'km_end' from public.mill_history where entity='vehicle_runs' and entity_id=%s", (r1,)) == "10562.0")
ry = one("owner", "insert into public.vehicle_runs (vehicle_id, day, to_place) values (%s, %s, 'Kakinada') returning id", (v1, Y))
ok("the owner adds an earlier day's trip", ry is not None)
e = err("vanboy", "update public.vehicle_runs set to_place='Peddapuram' where id=%s", (ry,))
ok("the keeper cannot change an earlier day's trip", e and "Only today's entries" in e, e)
ok("the office reads all trips; loads staff none", one("acc", "select count(*) from public.vehicle_runs") == 2 and one("staff", "select count(*) from public.vehicle_runs") == 0)
run("owner", "update public.vehicles set keeper_id=null where id=%s", (v1,), fetch=False)
ok("a keeper taken off the vehicle no longer sees or adds its trips", one("vanboy", "select count(*) from public.vehicle_runs") == 0
   and denied(err("vanboy", "insert into public.vehicle_runs (vehicle_id, day, to_place) values (%s, %s, 'X')", (v1, TODAY))))
run("owner", "update public.vehicles set keeper_id=%s where id=%s", (U["vanboy"], v1), fetch=False)

# ---------------------------------------------------------------- expenses
x1 = one("sup", "insert into public.mill_expenses (day, kind, unit_id, item, qty, qty_unit, amount) values (%s, 'mill', %s, 'Rope', 1, 'pcs', 100) returning id", (TODAY, u1))
x2 = one("sup", "insert into public.mill_expenses (day, kind, unit_id, item, qty, qty_unit, amount) values (%s, 'mill', %s, 'Diesel', 10, 'L', 1000) returning id", (TODAY, u1))
ok("mill staff enter today's mill expenses (item, quantity, amount)", x1 and x2)
e = err("sup", "insert into public.mill_expenses (day, kind, item, amount) values (%s, 'mill', 'Rope', 50)", (Y,))
ok("mill staff cannot enter an earlier day", e and "only fill in today" in e, e)
e = err("sup", "insert into public.mill_expenses (day, kind, item, amount) values (%s, 'monthly', 'Power bill', 5000)", (TODAY,))
ok("mill staff cannot enter monthly expenses", denied(e) or (e and "Monthly expenses" in e), e)
e = err("staff", "insert into public.mill_expenses (day, kind, item, amount) values (%s, 'mill', 'Tea', 50)", (TODAY,))
ok("loads staff cannot enter mill expenses", denied(e), e)
e = err("sup", "insert into public.mill_expenses (day, kind, item, amount) values (%s, 'mill', 'Rope', 0)", (TODAY,))
ok("an amount must be more than zero", e and "check" in e.lower(), e)
x3 = one("vanboy", "insert into public.mill_expenses (day, kind, vehicle_id, item, amount) values (%s, 'driver', %s, 'Given to driver', 500) returning id", (TODAY, v1))
ok("the van keeper enters money given to the driver", x3 is not None)
e = err("vanboy", "insert into public.mill_expenses (day, kind, vehicle_id, item, amount) values (%s, 'driver', %s, 'Given to driver', 500)", (TODAY, v2))
ok("the keeper cannot enter money for another vehicle", denied(e), e)
e = err("vanboy", "insert into public.mill_expenses (day, kind, vehicle_id, item, amount) values (%s, 'fuel', %s, 'Diesel', 2000)", (TODAY, v1))
ok("the keeper cannot enter vehicle fuel", denied(e) or (e and "entered by the owner" in e), e)
e = err("acc", "insert into public.mill_expenses (day, kind, vehicle_id, item, amount) values (%s, 'fuel', %s, 'Diesel', 2000)", (TODAY, v1))
ok("the accountant cannot enter vehicle fuel either (owner only)", e and "entered by the owner" in e, e)
x4 = one("owner", "insert into public.mill_expenses (day, kind, vehicle_id, item, qty, qty_unit, amount) values (%s, 'fuel', %s, 'Diesel', 20, 'L', 2000) returning id", (Y, v1))
ok("the owner enters vehicle fuel, any day", x4 is not None)
x5 = one("acc", "insert into public.mill_expenses (day, kind, unit_id, item, amount) values (%s, 'monthly', %s, 'Power bill', 5400) returning id", (TODAY - dt.timedelta(days=20), u1))
ok("the accountant enters a monthly expense for an earlier day", x5 is not None)
e = err("owner", "insert into public.mill_expenses (day, kind, item, amount) values (%s, 'driver', 'X', 10)", (TODAY,))
ok("vehicle money needs a vehicle", e and "check" in e.lower(), e)
e = err("owner", "insert into public.mill_expenses (day, kind, vehicle_id, item, amount) values (%s, 'mill', %s, 'X', 10)", (TODAY, v1))
ok("a mill expense has no vehicle", e and "check" in e.lower(), e)
ok("mill staff see only their own expenses", one("sup", "select count(*) from public.mill_expenses") == 2 and one("vanboy", "select count(*) from public.mill_expenses") == 1)
ok("the office sees every expense; loads staff none", one("acc", "select count(*) from public.mill_expenses") == 5 and one("staff", "select count(*) from public.mill_expenses") == 0)
ok("mill staff correct their own expense today; the change is kept", one("sup", "with u as (update public.mill_expenses set amount=120 where id=%s returning 1) select count(*) from u", (x1,)) == 1
   and one("owner", "select (old_row->>'amount') || '>' || (new_row->>'amount') from public.mill_history where entity='mill_expenses' and entity_id=%s", (x1,)) == "100.00>120.00")
ok("mill staff cannot change someone else's expense", one("sup", "with u as (update public.mill_expenses set amount=1 where id=%s returning 1) select count(*) from u", (x3,)) == 0)
e = err("sup", "update public.mill_expenses set day=%s where id=%s", (Y, x2))
ok("an expense cannot be moved to an earlier day", e and "Only today's entries" in e, e)
ok("mill staff remove their own expense today; the removal is kept", one("sup", "with u as (delete from public.mill_expenses where id=%s returning 1) select count(*) from u", (x2,)) == 1
   and one("owner", "select action from public.mill_history where entity='mill_expenses' and entity_id=%s", (x2,)) == "delete")
xo = one(None, "insert into public.mill_expenses (day, kind, item, amount, created_by) values (%s, 'mill', 'Old rope', 80, %s) returning id", (Y, U["sup"]))
e = err("sup", "update public.mill_expenses set amount=90 where id=%s", (xo,))
ok("mill staff cannot change yesterday's expense", e and "Only today's entries" in e, e)
ok("the owner changes any expense", one("owner", "with u as (update public.mill_expenses set amount=85 where id=%s returning 1) select count(*) from u", (xo,)) == 1)
ok("the accountant cannot change the owner's fuel entry", one("acc", "with u as (update public.mill_expenses set amount=1 where id=%s returning 1) select count(*) from u", (x4,)) == 0)
ok("created_by on an expense is the person who typed it", one("owner", "select created_by::text from public.mill_expenses where id=%s", (x3,)) == U["vanboy"])

# ---------------------------------------------------------------- history and outsiders
ok("only the owner reads the mill history", one("owner", "select count(*) from public.mill_history") >= 6 and one("acc", "select count(*) from public.mill_history") == 0
   and one("sup", "select count(*) from public.mill_history") == 0)
e = err("owner", "insert into public.mill_history (entity, action) values ('x', 'update')")
e1 = err("owner", "update public.mill_history set action='x'"); e2 = err("owner", "delete from public.mill_history")
ok("nobody writes, rewrites or deletes the history, not even the owner", denied(e) and denied(e1) and denied(e2), (e, e1, e2))
ok("an unapproved login sees nothing", one("stranger", "select count(*) from public.vehicles") == 0 and one("stranger", "select count(*) from public.mill_expenses") == 0
   and one("stranger", "select count(*) from public.mill_units") == 0)
for t in ["mill_units", "mill_workers", "mill_attendance", "vehicles", "vehicle_runs", "mill_expenses", "mill_history"]:
    ok(f"anonymous has no access to {t}", one(None, "select has_table_privilege('anon', %s, 'select')", (f"public.{t}",)) is False)
ok("anonymous cannot run the keeper check", one(None, "select has_function_privilege('anon', 'public.v2_keeper(bigint)', 'execute')") is False)

print(f"\n{sum(results)} passed, {len(results) - sum(results)} failed")
sys.exit(0 if all(results) else 1)
