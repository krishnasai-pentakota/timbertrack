"""Database tests for app 3.16.1 (migration 020): found in the full check of the app, 4 Dec 2026.
- a truck that has left (In transit, Delivered, Completed): staff cannot change its sawmills or wood items (only the office);
- a load the owner cancelled: only the owner (Planning permission) can change it, its sawmills or its wood items.
Older notes from the Mill tests follow.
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

U = {"owner": "e0000000-0000-0000-0000-000000000001", "acc": "e0000000-0000-0000-0000-000000000002",
     "staff": "e0000000-0000-0000-0000-000000000003", "sup": "e0000000-0000-0000-0000-000000000004",
     "vanboy": "e0000000-0000-0000-0000-000000000005", "stranger": "e0000000-0000-0000-0000-000000000006"}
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
buyer = one("owner", "insert into public.parties (kind, name) values ('buyer', 'Buyer A') returning id")
mill = one("staff", "insert into public.sawmills (name, place) values ('Sawmill A', 'Rajam') returning id")
mill2 = one("staff", "insert into public.sawmills (name, place) values ('Sawmill B', 'Rajam') returning id")


def new_truck(no):
    lid = one("staff", "insert into public.loads (vehicle_no, truck_stage, party_id, capacity_t, driver_name) values (%s, 'under_loading', null, 30, 'Driver') returning id", (no,))
    run("staff", "insert into public.load_files (load_id, kind, storage_path) values (%s, 'Driver with truck', %s)", (lid, f"t/{lid}/d.jpg"), fetch=False)
    a = one("staff", "insert into public.load_allocations (load_id, sawmill_id) values (%s, %s) returning id", (lid, mill))
    ln = one("staff", "insert into public.load_lines (allocation_id, load_id, sawmill_id, wood_type, size_grade, quantity, unit, line_status) values (%s, 0, 0, 'Teak', 'large', 100, 'CFT', 'done') returning id", (a,))
    run("staff", "insert into public.load_files (load_id, allocation_id, kind, storage_path) values (%s, %s, 'Weigh slip', %s)", (lid, a, f"t/{lid}/s.jpg"), fetch=False)
    return lid, a, ln


# ---------------------------------------------------------------- a truck that has left
L, A, LN = new_truck("AP39TV1001")
ok("staff mark the truck Loaded", one("staff", "with u as (update public.loads set truck_stage='loaded' where id=%s returning 1) select count(*) from u", (L,)) == 1)
ok("staff can still correct a quantity while the truck is Loaded (not left yet)", one("staff", "with u as (update public.load_lines set quantity=101 where id=%s returning 1) select count(*) from u", (LN,)) == 1)
ok("the accountant moves it to In transit", one("acc", "with u as (update public.loads set truck_stage='in_transit' where id=%s returning 1) select count(*) from u", (L,)) == 1)
e = err("staff", "update public.load_lines set quantity=150 where id=%s", (LN,))
ok("3.16.1: staff cannot change a wood item after the truck has left", e and "This truck has left" in e, e)
e = err("staff", "update public.load_allocations set party_name='X' where id=%s", (A,))
ok("3.16.1: staff cannot change a sawmill after the truck has left", e and "This truck has left" in e, e)
e = err("staff", "insert into public.load_allocations (load_id, sawmill_id) values (%s, %s)", (L, mill2))
ok("3.16.1: staff cannot add a sawmill after the truck has left", e and "This truck has left" in e, e)
e = err("staff", "delete from public.load_lines where id=%s", (LN,))
ok("3.16.1: staff cannot remove a wood item after the truck has left", e and "This truck has left" in e, e)
ok("the quantity is unchanged", one("owner", "select quantity from public.load_lines where id=%s", (LN,)) == 101)
ok("the accountant can still correct it (office)", one("acc", "with u as (update public.load_lines set quantity=102 where id=%s returning 1) select count(*) from u", (LN,)) == 1)
ok("staff can still add a photo to the truck after it left", one("staff", "insert into public.load_files (load_id, kind, storage_path) values (%s, 'Other', 'late/1.jpg') returning id", (L,)) is not None)

# ---------------------------------------------------------------- a cancelled load
K, KA, KLN = new_truck("AP39TV1002")
ok("the owner cancels a load", one("owner", "with u as (update public.loads set truck_stage='cancelled' where id=%s returning 1) select count(*) from u", (K,)) == 1)
e = err("staff", "update public.loads set truck_stage='under_loading' where id=%s", (K,))
ok("3.16.1: staff cannot bring back a cancelled load", e and "cancelled by the owner" in e, e)
e = err("staff", "update public.loads set driver_name='Someone' where id=%s", (K,))
ok("3.16.1: staff cannot change a cancelled load", e and "cancelled by the owner" in e, e)
e = err("staff", "update public.load_lines set quantity=5 where id=%s", (KLN,))
e2 = err("staff", "insert into public.load_allocations (load_id, sawmill_id) values (%s, %s)", (K, mill2))
ok("3.16.1: staff cannot change or add sawmills and items on a cancelled load", e and "cancelled by the owner" in e and e2 and "cancelled by the owner" in e2, (e, e2))
e = err("acc", "update public.loads set truck_stage='under_loading' where id=%s", (K,))
ok("3.16.1: the accountant cannot bring it back either (owner only)", e and "cancelled by the owner" in e, e)
ok("the owner can bring a cancelled load back", one("owner", "with u as (update public.loads set truck_stage='under_loading' where id=%s returning 1) select count(*) from u", (K,)) == 1)
ok("then staff work on it again as usual", one("staff", "with u as (update public.load_lines set quantity=99 where id=%s returning 1) select count(*) from u", (KLN,)) == 1)
ok("the owner can still delete a cancelled load with its sawmills and items", one("owner", "with u as (update public.loads set truck_stage='cancelled' where id=%s returning 1) select count(*) from u", (K,)) == 1
   and one("owner", "with u as (delete from public.loads where id=%s returning 1) select count(*) from u", (K,)) == 1)

print(f"\n{sum(results)} passed, {len(results) - sum(results)} failed")
sys.exit(0 if all(results) else 1)
