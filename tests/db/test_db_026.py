"""Database tests for update 026 (8 Dec 2026, security fixes).
- Mills App logins (role 'mill') cannot read or change any Loads data or the lorry-files storage bucket;
  their own Mills App book keeps working.
- A new sign-up never becomes owner once the database has people in it, even if no owner is active."""
import json, os, sys
import psycopg
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from config import DSN, reset_db
reset_db()

U = {"owner": "d6000000-0000-0000-0000-000000000001", "staff": "d6000000-0000-0000-0000-000000000002",
     "mill": "d6000000-0000-0000-0000-000000000003", "acc": "d6000000-0000-0000-0000-000000000004"}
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


def denied(e): return bool(e) and ("row-level security" in e or "permission denied" in e or "not allowed" in e)


for k, uid in U.items():
    run(None, "insert into auth.users (instance_id, id, aud, role, email) values ('00000000-0000-0000-0000-000000000000', %s, 'authenticated', 'authenticated', %s)", (uid, f"{k}@t026.test"), fetch=False)
ok("first login of an empty database becomes the active owner (first setup)", run(None, "select role, active from public.profiles where id=%s", (U["owner"],)) == [("owner", True)])
ok("the second login is an inactive staff member", run(None, "select role, active from public.profiles where id=%s", (U["staff"],)) == [("staff", False)])
run(None, "update public.profiles set active=true, full_name='Ravi' where id=%s", (U["staff"],), fetch=False)
run(None, "update public.profiles set active=true, role='accountant', perm_finance=true where id=%s", (U["acc"],), fetch=False)
UNIT = one("owner", "insert into public.mill_units (name) values ('Sabbavaram Mill') returning id")
run(None, "update public.profiles set active=true, role='mill', perm_mill=true, perm_mill_att=true, full_name='Suresh', mill_unit_id=%s where id=%s", (UNIT, U["mill"]), fetch=False)

MILL = one("owner", "insert into public.sawmills (name, place) values ('Durga Saw Mill','Peddapuram') returning id")
BUY = one("owner", "insert into public.parties (name, city, kind) values ('Goel Timber','Bornada','buyer') returning id")
L = one("owner", "insert into public.loads (party_id, destination, vehicle_no, change_reason) values (%s,'Bornada','AP31TB1111','Order') returning id", (BUY,))
run("owner", "insert into public.load_files (load_id, kind, storage_path, mime_type) values (%s,'Driver with truck','v2/1/driver.jpg','image/jpeg')", (L,), fetch=False)
run("owner", "update public.loads set truck_stage='going_to_load', change_reason='On the way' where id=%s", (L,), fetch=False)
A = one("owner", "insert into public.load_allocations (load_id, sawmill_id) values (%s,%s) returning id", (L, MILL))
run("owner", "insert into public.load_lines (load_id, sawmill_id, allocation_id, wood_type, unit, quantity, size_grade) values (%s,%s,%s,'Mango','CFT',100,'large')", (L, MILL, A), fetch=False)
run(None, "insert into storage.objects (bucket_id, name, owner) values ('lorry-files','v2/1/driver.jpg',%s)", (U["owner"],), fetch=False)

# ---- staff and accountant still see Loads
ok("loads staff still see the load, its items, sawmills and photos",
   (one("staff", "select count(*) from public.loads"), one("staff", "select count(*) from public.load_lines"), one("staff", "select count(*) from public.load_allocations"), one("staff", "select count(*) from public.load_files"), one("staff", "select count(*) from storage.objects")) == (1, 1, 1, 1, 1))
ok("accountant still sees the load", one("acc", "select count(*) from public.v_loads") == 1)

# ---- Mills App login: nothing from Loads
for t in ["loads", "v_loads", "load_lines", "v_lines", "load_allocations", "load_files", "load_tallies", "storage.objects"]:
    tbl = t if "." in t else "public." + t
    ok(f"mill login reads no rows from {t}", one("mill", f"select count(*) from {tbl}") == 0)
ok("mill login cannot add a load", denied(err("mill", "insert into public.loads (destination, vehicle_no, truck_stage, change_reason) values ('X','AP00XX0000','going_to_load','x')")))
ok("mill login cannot add an item to a load", denied(err("mill", "insert into public.load_lines (load_id, sawmill_id, allocation_id, wood_type, unit, quantity) values (%s,%s,%s,'Teak','CFT',1)", (L, MILL, A))))
ok("mill login cannot add a photo record to a load", denied(err("mill", "insert into public.load_files (load_id, kind, storage_path) values (%s,'Other','v2/1/x.jpg')", (L,))))
ok("mill login cannot upload into the lorry files", denied(err("mill", "insert into storage.objects (bucket_id, name, owner) values ('lorry-files','v2/1/y.jpg',%s)", (U["mill"],))))
run("mill", "update public.loads set destination='Hacked', change_reason='x' where id=%s", (L,), fetch=False)
run("mill", "delete from public.load_lines where load_id=%s", (L,), fetch=False)
ok("mill login's edit and delete on Loads change nothing", one(None, "select destination from public.loads where id=%s", (L,)) == "Bornada" and one(None, "select count(*) from public.load_lines") == 1)
ok("mill login cannot post an update on a load", denied(err("mill", "select public.v2_post_note(%s, 'hello')", (L,))))
ok("mill login cannot mark loads as checked", denied(err("mill", "select public.v2_mark_checked(array[%s]::bigint[])", (L,))))
ok("mill login cannot add a sawmill", denied(err("mill", "insert into public.sawmills (name) values ('Fake Mill')")))

# ---- Mills App still works for the mill login
run("mill", "insert into public.mill_cash (unit_id, day, direction, amount, category, description) values (%s, public.v2_today(), 'in', 1000, 'From owner', 'Cash')", (UNIT,), fetch=False)
ok("mill login still writes and reads its own mill book", one("mill", "select count(*) from public.mill_cash") == 1)
ok("mill login still sees its own mill", run("mill", "select name from public.mill_units") == [("Sabbavaram Mill",)])
ok("staff can still post an update on a load", err("staff", "select public.v2_post_note(%s, 'Truck reached')", (L,)) is None)

# ---- sign-up when no owner is active
run(None, "update public.profiles set active=false where id=%s", (U["owner"],), fetch=False)
NEW = "d6000000-0000-0000-0000-000000000099"
run(None, "insert into auth.users (instance_id, id, aud, role, email) values ('00000000-0000-0000-0000-000000000000', %s, 'authenticated', 'authenticated', 'stranger@t026.test')", (NEW,), fetch=False)
ok("with no active owner, a new sign-up is still an inactive staff member (not owner)", run(None, "select role, active from public.profiles where id=%s", (NEW,)) == [("staff", False)])
U["new"] = NEW
ok("that sign-up sees no loads", one("new", "select count(*) from public.loads") == 0)

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
