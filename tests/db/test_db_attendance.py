"""Database tests for attendance and daily updates (migration 018, app 3.15).
Rules (owner's answers 3 Dec 2026, decisions 4 Dec 2026):
- everyone with a login marks only their own attendance, only for today (India time);
- they can change or remove their own entry the same day only; after that only the owner can;
- only the owner marks overtime, holidays and weekly targets, and only the owner sees everyone;
- every change or removal is kept in attendance_history (owner only)."""
import datetime as dt
import json, os, sys
import psycopg
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from config import DSN, reset_db
reset_db()

U = {"owner": "c0000000-0000-0000-0000-000000000001", "acc": "c0000000-0000-0000-0000-000000000002",
     "staff": "c0000000-0000-0000-0000-000000000004", "staff2": "c0000000-0000-0000-0000-000000000005",
     "stranger": "c0000000-0000-0000-0000-000000000006"}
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


for k, uid in U.items():
    run(None, "insert into auth.users (instance_id, id, aud, role, email) values ('00000000-0000-0000-0000-000000000000', %s, 'authenticated', 'authenticated', %s)", (uid, f"{k}@test.local"), fetch=False)
run(None, "update public.profiles set active=true, role='accountant', full_name='Accountant', perm_finance=true where id=%s", (U["acc"],), fetch=False)
run(None, "update public.profiles set active=true, role='staff', full_name='Ravi' where id=%s", (U["staff"],), fetch=False)
run(None, "update public.profiles set active=true, role='staff', full_name='Suresh' where id=%s", (U["staff2"],), fetch=False)

TODAY = one(None, "select public.v2_today()")
IST = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=5, minutes=30)).date()
ok("v2_today is today's date in India", TODAY == IST, (TODAY, IST))
Y = TODAY - dt.timedelta(days=1)

# ---------------------------------------------------------------- marking today
a1 = one("staff", "insert into public.attendance (person_id, day, mark) values (%s, %s, 'present') returning id", (U["staff"], TODAY))
ok("staff mark themselves present for today", a1 is not None)
ok("marked time and marker are kept", run("owner", "select created_by::text, marked_at is not null from public.attendance where id=%s", (a1,))[0] == (U["staff"], True))
e = err("staff", "insert into public.attendance (person_id, day, mark) values (%s, %s, 'present')", (U["staff"], TODAY))
ok("one mark per person per day", e and "duplicate key" in e, e)
e = err("staff", "insert into public.attendance (person_id, day, mark) values (%s, %s, 'present')", (U["staff2"], TODAY))
ok("staff cannot mark someone else", e and ("row-level security" in e or "your own day" in e), e)
e = err("staff", "insert into public.attendance (person_id, day, mark) values (%s, %s, 'present')", (U["staff"], Y))
ok("staff cannot fill in an earlier day", e and "only fill in today" in e, e)
e = err("staff", "insert into public.attendance (person_id, day, mark) values (%s, %s, 'present')", (U["staff"], TODAY + dt.timedelta(days=1)))
ok("staff cannot fill in a future day", e and "only fill in today" in e, e)
e = err("staff", "insert into public.attendance (person_id, day, mark) values (%s, %s, 'late')", (U["staff"], TODAY))
ok("only present, half day or absent", e and "check" in e.lower(), e)
ok("staff change their own mark the same day (half day, with a day-end note)",
   one("staff", "with u as (update public.attendance set mark='half', day_note='Went to two mills' where id=%s returning 1) select count(*) from u", (a1,)) == 1)
e = err("staff", "update public.attendance set overtime=true where id=%s", (a1,))
ok("only the owner marks overtime", e and "Only the owner marks overtime" in e, e)
a2 = one("staff2", "insert into public.attendance (person_id, day, mark, note) values (%s, %s, 'absent', 'Fever') returning id", (U["staff2"], TODAY))
ok("staff can mark themselves absent with a reason", a2 is not None)

# ---------------------------------------------------------------- who sees what
ok("staff see only their own attendance", run("staff", "select person_id::text from public.attendance") == [(U["staff"],)])
ok("the accountant sees only their own (none yet)", one("acc", "select count(*) from public.attendance") == 0)
ok("the owner sees everyone", one("owner", "select count(*) from public.attendance") == 2)
ok("an unapproved login sees nothing", one("stranger", "select count(*) from public.attendance") == 0)
e = err("stranger", "insert into public.attendance (person_id, day, mark) values (%s, %s, 'present')", (U["stranger"], TODAY))
ok("an unapproved login cannot mark attendance", e and "row-level security" in e, e)
for t in ["attendance", "day_visits", "holidays", "weekly_targets", "attendance_history"]:
    ok(f"anonymous has no access to {t}", one(None, "select has_table_privilege('anon', %s, 'select')", (f"public.{t}",)) is False)

# ---------------------------------------------------------------- earlier days: owner only, with history
old = one("owner", "insert into public.attendance (person_id, day, mark) values (%s, %s, 'present') returning id", (U["staff"], Y))
ok("the owner can fill in an earlier day for someone", old is not None)
e = err("staff", "update public.attendance set mark='absent' where id=%s", (old,))
ok("staff cannot change yesterday", e and "Only today's entry can be changed" in e, e)
e = err("staff", "delete from public.attendance where id=%s", (old,))
ok("staff cannot remove yesterday", e and "Only today's entry can be changed" in e, e)
e = err("staff", "update public.attendance set day=%s where id=%s", (Y, a1))
ok("staff cannot move today's entry to another day", e and "Only today's entry can be changed" in e, e)
ok("the owner corrects yesterday and adds overtime",
   one("owner", "with u as (update public.attendance set mark='half', overtime=true, note='Left early, came back for loading' where id=%s returning 1) select count(*) from u", (old,)) == 1)
h = run("owner", "select entity, action, old_row->>'mark', new_row->>'mark', (new_row->>'overtime')::boolean, actor::text from public.attendance_history where entity_id=%s order by id", (old,))
ok("history keeps who changed what (old and new value)", h == [("attendance", "update", "present", "half", True, U["owner"])], h)
ok("staff and the accountant cannot read the history", one("staff", "select count(*) from public.attendance_history") == 0 and one("acc", "select count(*) from public.attendance_history") == 0)
e = err("staff", "insert into public.attendance_history (entity, action) values ('attendance', 'update')")
ok("nobody can write history by hand", e and ("row-level security" in e or "permission denied" in e), e)
e1 = err("owner", "update public.attendance_history set action='x'"); e2 = err("owner", "delete from public.attendance_history")
ok("nobody can rewrite or delete history, not even the owner", e1 and "permission denied" in e1 and e2 and "permission denied" in e2, (e1, e2))
ok("a same-day change by staff is kept in history too", one("owner", "select count(*) from public.attendance_history where entity_id=%s and action='update'", (a1,)) == 1)
ok("staff can remove today's own entry", one("staff2", "with d as (delete from public.attendance where id=%s returning 1) select count(*) from d", (a2,)) == 1
   and one("owner", "select count(*) from public.attendance_history where entity_id=%s and action='delete'", (a2,)) == 1)

# ---------------------------------------------------------------- daily updates (places and work)
mill = one("owner", "insert into public.sawmills (name, place) values ('Durga Saw Mill', 'Peddapuram') returning id")
v1 = one("staff", "insert into public.day_visits (person_id, day, sawmill_id, place, work) values (%s, %s, %s, 'Durga Saw Mill', 'Checked 300 CFT teak, loading tomorrow') returning id", (U["staff"], TODAY, mill))
v2 = one("staff", "insert into public.day_visits (person_id, day, place, work) values (%s, %s, 'Rajahmundry market', 'Asked prices for acacia') returning id", (U["staff"], TODAY))
ok("staff add today's places with what they did (a saved mill or any place)", v1 and v2)
e = err("staff", "insert into public.day_visits (person_id, day, place, work) values (%s, %s, ' ', 'x')", (U["staff"], TODAY))
ok("a place is required", e and "check" in e.lower(), e)
e = err("staff", "insert into public.day_visits (person_id, day, place, work) values (%s, %s, 'Mill', 'x')", (U["staff"], Y))
ok("staff cannot add a place for an earlier day", e and "only fill in today" in e, e)
ok("staff edit today's place", one("staff", "with u as (update public.day_visits set work='Checked 320 CFT teak' where id=%s returning 1) select count(*) from u", (v1,)) == 1)
ok("Suresh does not see Ravi's places", one("staff2", "select count(*) from public.day_visits") == 0)
ok("the owner sees Ravi's places", one("owner", "select count(*) from public.day_visits where person_id=%s", (U["staff"],)) == 2)
vy = one("owner", "insert into public.day_visits (person_id, day, place, work) values (%s, %s, 'Office', 'Paperwork') returning id", (U["staff"], Y))
e = err("staff", "update public.day_visits set work='changed' where id=%s", (vy,))
ok("staff cannot change an earlier day's place", e and "Only today's entry can be changed" in e, e)
ok("removing a mill keeps the place text", one("owner", "with d as (delete from public.sawmills where id=%s returning 1) select count(*) from d", (mill,)) == 1
   and run("owner", "select sawmill_id, place from public.day_visits where id=%s", (v1,)) == [(None, "Durga Saw Mill")])

# ---------------------------------------------------------------- holidays and weekly targets
ok("the owner marks a holiday", one("owner", "insert into public.holidays (day, name) values (%s, 'Festival') returning name", (TODAY + dt.timedelta(days=3),)) == "Festival")
ok("everyone with a login sees holidays", one("staff", "select count(*) from public.holidays") == 1 and one("acc", "select count(*) from public.holidays") == 1)
e = err("staff", "insert into public.holidays (day, name) values (%s, 'My holiday')", (TODAY + dt.timedelta(days=4),))
ok("staff cannot add holidays", e and "row-level security" in e, e)
SUN = TODAY - dt.timedelta(days=(TODAY.weekday() + 1) % 7)
ok("the owner sets a weekly target for a person", one("owner", "insert into public.weekly_targets (person_id, week_start, target) values (%s, %s, 'Visit 5 mills; 3 trucks loaded') returning target", (U["staff"], SUN)) is not None)
e = err("owner", "insert into public.weekly_targets (person_id, week_start, target) values (%s, %s, 'x')", (U["staff2"], SUN + dt.timedelta(days=1)))
ok("a week starts on Sunday", e and "check" in e.lower(), e)
ok("staff see their own target only", run("staff", "select target from public.weekly_targets") == [("Visit 5 mills; 3 trucks loaded",)] and one("staff2", "select count(*) from public.weekly_targets") == 0)
e = err("staff", "update public.weekly_targets set target='less' where person_id=%s", (U["staff"],))
ok("staff cannot change their target", (e is None and one("owner", "select target from public.weekly_targets where person_id=%s", (U["staff"],)) == "Visit 5 mills; 3 trucks loaded") or (e and "row-level security" in e), e)

print(f"\n{sum(results)} passed, {len(results) - sum(results)} failed")
sys.exit(0 if all(results) else 1)
