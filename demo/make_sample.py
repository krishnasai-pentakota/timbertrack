"""Builds the SAMPLE data for the Aditya Traders demo (app 3.6).

Every action runs as a named person through the REAL database (supabase/schema.sql) on
the local test Postgres, so history, flags, stage rules, permissions and money
maths are exactly what the live app does. Times are moved onto a realistic
timeline (1 to 26 Nov 2026, IST).

People: one shared owner login ("Owner"), the accountant ("Accountant"), 10 staff. Staff stop at Loaded (3.12).
Owner enters sawmill rates and all freight / charges; the accountant bills and
records payments; staff add trucks (straight at Under loading), add each sawmill when the truck
is there, add wood items, finish loading with the weigh slip, move the truck along and send short
updates; the owner completes delivered loads with a note.
All names, sawmills, buyers, rates and amounts are invented SAMPLE values.
GST is left at 0: the rate is the accountant's call and is not confirmed.
Output: sample_data.json (rows of every table) for the demo page."""
import json, os, random, subprocess, sys, datetime as dt
import psycopg
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests"))
from config import DSN, WORKBOOK, reset_db

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sample_data.json")
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
random.seed(32)
reset_db()
conn = psycopg.connect(DSN, autocommit=True)

# ---------------------------------------------------------------- people
P = {}
people = [("owner", "Owner", "owner", None, "owner@adityatraders.demo", False),
          ("acc", "Accountant", "accountant", None, "accounts@adityatraders.demo", True)]
staff_names = ["Ravi", "Suresh", "Prasad", "Naidu", "Kiran", "Srinu", "Raju", "Venkat", "Murali", "Gopi"]
for i, n in enumerate(staff_names, 1):
    ph = f"98480{i:05d}"; people.append((n.lower(), n, "staff", ph, f"{ph}@staff.adityatraders.in", False))
# 3.16: two Mill staff logins (sample): Kittu, the mill supervisor (attendance sheet and mill expenses), and Babu, who runs the van
people += [("kittu", "Kittu", "mill", "9848000011", "9848000011@staff.adityatraders.in", False), ("babu", "Babu", "mill", "9848000012", "9848000012@staff.adityatraders.in", False)]
# 3.18: the second mill's supervisor (sample)
people += [("chinna", "Chinna", "mill", "9848000013", "9848000013@staff.adityatraders.in", False)]
for i, (k, name, role, phone, email, fin) in enumerate(people, 1):
    uid = f"d0000000-0000-0000-0000-{i:012d}"; P[k] = uid
    conn.execute("insert into auth.users (instance_id,id,aud,role,email) values ('00000000-0000-0000-0000-000000000000',%s,'authenticated','authenticated',%s)", (uid, email))
    conn.execute("update public.profiles set full_name=%s, role=%s, phone=%s, active=true, perm_finance=%s where id=%s", (name, role, phone, fin, uid))
conn.execute("update public.profiles set perm_mill = true, perm_mill_att = (full_name in ('Kittu', 'Chinna')) where role = 'mill'")
conn.execute("update public.profiles set created_at = '2026-10-30 10:00+05:30'")

CLOCK = [dt.datetime(2026, 11, 1, 9, 0, tzinfo=IST)]
STAMPED = {"activity": ["at"], "load_reviews": ["reviewed_at"], "loads": ["created_at", "updated_at"], "load_allocations": ["created_at", "updated_at", "reached_at"],
           "load_lines": ["created_at", "updated_at"], "line_prices": ["updated_at"], "load_costs": ["created_at", "updated_at"], "load_billing": ["updated_at"],
           "payments": ["created_at", "updated_at"], "load_files": ["created_at"], "sawmill_rates": ["created_at"], "load_tallies": ["created_at", "updated_at"]}

# Piece tallies are built from the owner's own workbook counts (Mango; tests/db/workbook_tally_counts.json),
# shuffled a little so no two sample trucks are the same.
WBK = json.load(open(WORKBOOK))
SHEETS = {t: [v["counts"] for v in WBK["sheets"].values() if v["thickness"] == t] for t in ("1", "2")}


def tally_counts(target):
    c = {"1": {}, "2": {}}; total = 0
    def add(t, sheet):
        for k, n in sheet.items():
            n2 = max(0, n + random.randint(-2, 2)) if n > 3 else n
            if n2: c[t][k] = c[t].get(k, 0) + n2
    while total < target - 160:
        add("2", random.choice(SHEETS["2"])); total += 305
    for sh in random.sample(SHEETS["1"], random.randint(1, 3)):
        add("1", sh)
    return {k: v for k, v in c.items() if v}


def fix_times(t):
    conn.execute("set session_replication_role = replica")     # moving sample timestamps is not a business change: no triggers
    for tbl, cols in STAMPED.items():
        for c in cols:
            conn.execute(f"update public.{tbl} set {c} = %s where {c} > now() - interval '10 minutes'", (t,))
    conn.execute("set session_replication_role = origin")


def run(who, sql, params=(), t=None):
    t = t or CLOCK[0]
    with conn.cursor() as c:
        c.execute("set role authenticated")
        c.execute("select set_config('request.jwt.claims', %s, false)", (json.dumps({"sub": P[who], "role": "authenticated"}),))
        try:
            c.execute(sql, params); r = c.fetchall() if c.description else None
        finally:
            c.execute("reset role")
    fix_times(t); return r


def one(who, sql, params=()):
    r = run(who, sql, params); return r[0][0] if r else None


def at(t): CLOCK[0] = t


def step(h):
    CLOCK[0] = CLOCK[0] + dt.timedelta(hours=h); return CLOCK[0]

# ---------------------------------------------------------------- masters (owner)
run("owner", "insert into public.wood_types (name, sort) values ('Neem', 5) on conflict (name) do nothing")
run("owner", "insert into public.wood_types (name, sort) values ('Firewood', 6) on conflict (name) do nothing")
mills = [("Sri Lakshmi Saw Mill", "Rajanagaram", "Appa Rao"), ("Durga Saw Mill", "Peddapuram", "Satyanarayana"), ("Venkateswara Timber Depot", "Peddapuram", "Ramana"),
         ("Sai Ram Saw Mill", "Narsipatnam", "Chinna Rao"), ("Annapurna Saw Mill", "Rajam", "Krishna"), ("Sri Rama Wood Works", "Anandapuram", "Ramu"),
         ("Kanaka Durga Saw Mill", "Yelamanchili", "Nookaraju"), ("Satya Sai Saw Mill", "Pendurthi", "Babji"), ("Padmavathi Saw Mill", "Pithapuram", "Suri Babu"),
         ("Gowri Shankar Saw Mill", "Rajam", "Ganesh")]
M = [one("owner", "insert into public.sawmills (name, place, area) values (%s,%s,%s) returning id", (n, pl, pl)) for (n, pl, c) in mills]
for i, ((n, pl, c), mid) in enumerate(zip(mills, M)):   # 3.12: contacts are office-only
    run("owner", "insert into public.sawmill_contacts (sawmill_id, contact_name, phone) values (%s,%s,%s)", (mid, c, f"94400{i + 1:05d}"))
buyers = [("Goel Timber Store", "Yamunanagar", "Haryana", 15), ("Shree Balaji Timbers", "Jodhpur", "Rajasthan", 30), ("Mahaveer Wood Traders", "Kishangarh", "Rajasthan", 30),
          ("Jain Plywood & Timber", "Jaipur", "Rajasthan", 21), ("Annapurna Traders", "Koraput", "Odisha", 30)]
B = [one("owner", "insert into public.parties (name, city, state, kind, credit_days, phone) values (%s,%s,%s,'buyer',%s,%s) returning id", (n, c, st, cd, f"98120{i + 1:05d}")) for i, (n, c, st, cd) in enumerate(buyers)]
trans = [("Sri Sai Transport", "Rajahmundry"), ("Godavari Roadlines", "Kakinada"), ("Vizag Golden Carriers", "Visakhapatnam")]
T = [one("owner", "insert into public.parties (name, city, state, kind, phone) values (%s,%s,'Andhra Pradesh','transporter',%s) returning id", (n, c, f"99490{i + 1:05d}")) for i, (n, c) in enumerate(trans)]
BASE = {"small": 340, "medium": 355, "large": 370}
for m in M:
    d = random.choice([-10, -5, 0, 0, 5])
    for g, r in BASE.items():
        run("owner", "insert into public.sawmill_rates (sawmill_id, wood_type, size_grade, unit, rate, effective_from, change_reason) values (%s,'Country Wood',%s,'CFT',%s,'2026-11-01','Agreed on visit')", (m, g, r + d))
    run("owner", "insert into public.sawmill_rates (sawmill_id, wood_type, size_grade, unit, rate, effective_from, change_reason) values (%s,'Acacia',null,'CFT',%s,'2026-11-01','Agreed on visit')", (m, 330 + d))
    run("owner", "insert into public.sawmill_rates (sawmill_id, wood_type, size_grade, unit, rate, effective_from, change_reason) values (%s,'Teak',null,'Tons',%s,'2026-11-01','Agreed on visit')", (m, 40000 + 100 * d))
at(dt.datetime(2026, 11, 15, 10, 0, tzinfo=IST))
for m in M[:2]:
    run("owner", "insert into public.sawmill_rates (sawmill_id, wood_type, size_grade, unit, rate, effective_from, change_reason) values (%s,'Country Wood','large','CFT',380,'2026-11-15','Sawmill raised the large-size rate')", (m,))

STAFF = ["ravi", "suresh", "prasad", "naidu", "kiran", "srinu", "raju"]
DRIVERS = ["Ramesh", "Sankar", "Yadagiri", "Balu", "Raju Singh", "Mohan Lal", "Appala Naidu", "Sattibabu", "Harpal", "Govind"]
ORDER = ["planning", "truck_fixed", "under_loading", "loaded", "in_transit", "delivered", "completed"]


def plate():
    return f"AP{random.choice(['39', '05', '31', '37'])}T{random.choice('ABUVWX')}{random.randint(1000, 9999)}"


def card_rate(mill, wood, grade, unit, day):
    return one("owner", "select rate from public.sawmill_rates where sawmill_id=%s and wood_type=%s and unit=%s and (size_grade=%s or size_grade is null) and effective_from <= %s order by (size_grade is null), effective_from desc, id desc limit 1", (mill, wood, unit, grade, day))


def build(target, start, bill=None, cancel=False, single=False, staff_registered=False, fresh=False):
    at(start)
    s1, s2 = random.sample(STAFF, 2)
    buyer = random.choice(B); dest = buyers[B.index(buyer)]; cap = random.choice([30, 35, 35])
    tgt = ORDER.index(target)
    if staff_registered and tgt >= 2 and not cancel:   # staff registers a truck that arrived; the owner fixes the party
        lid = one(s1, "insert into public.loads (load_date, vehicle_no, capacity_t, driver_name, driver_phone, truck_stage, change_reason) values (%s,%s,%s,%s,%s,'under_loading','Truck added') returning id",
                  (start.date(), plate(), cap, random.choice(DRIVERS), f"9{random.randint(100000000, 999999999)}"))
        run(s1, "insert into public.load_files (load_id, kind, storage_path, file_name, mime_type) values (%s,'Driver with truck',%s,'driver.jpg','image/svg+xml')", (lid, f"demo/driver-{lid}.svg"))
        step(2); run("owner", "update public.loads set party_id=%s, destination=%s, destination_state=%s, change_reason='Party fixed' where id=%s", (buyer, dest[1], dest[2], lid))
        run("owner", "insert into public.load_costs (load_id, cost_type, amount, paid_on, change_reason) values (%s,'Truck Freight',%s,%s,'Freight agreed')", (lid, random.choice([88000, 95000, 99000]), CLOCK[0].date()))
    else:
        lid = one("owner", "insert into public.loads (load_date, capacity_t, party_id, destination, destination_state, change_reason) values (%s,%s,%s,%s,%s,%s) returning id",
                  (start.date(), cap, buyer, dest[1], dest[2], random.choice([f"{dest[0]} asked for one load", "Order taken on call", "Regular order"])))
        if random.random() < .6:
            step(2); run("owner", "select public.v2_post_note(%s,%s,false)", (lid, random.choice(["Asked Sri Lakshmi and Durga: about 700 CFT ready by Thursday", "Two sawmills have stock, checking a third", "Sawmill says wood ready after 2 days"])))
        if cancel:
            step(20); run("owner", "update public.loads set truck_stage='cancelled', change_reason='Party postponed the order' where id=%s", (lid,)); return lid
        if tgt < 1: return lid
        step(random.randint(5, 20)); tr = random.choice(T)
        run("owner", "update public.loads set vehicle_no=%s, driver_name=%s, driver_phone=%s, transporter_id=%s, truck_stage='truck_fixed', change_reason=%s where id=%s",
            (plate(), random.choice(DRIVERS), f"9{random.randint(100000000, 999999999)}", tr, f"Truck booked with {trans[T.index(tr)][0]}", lid))
        run("owner", "insert into public.load_costs (load_id, cost_type, amount, paid_to, paid_on, change_reason) values (%s,'Truck Freight',%s,%s,%s,'Freight agreed')",
            (lid, random.choice([85000, 92000, 95000, 98000, 105000]), trans[T.index(tr)][0], CLOCK[0].date()))
        if tgt < 2: return lid
        step(random.randint(3, 12)); run("owner", "update public.loads set truck_stage='under_loading', change_reason='Truck at the first sawmill' where id=%s", (lid,))
        step(1); run(s1, "insert into public.load_files (load_id, kind, storage_path, file_name, mime_type) values (%s,'Driver with truck',%s,'driver.jpg','image/svg+xml')", (lid, f"demo/driver-{lid}.svg"))
        if random.random() < .5:
            run(s1, "insert into public.load_files (load_id, kind, storage_path, file_name, mime_type) values (%s,'Driving licence',%s,'dl.jpg','image/svg+xml')", (lid, f"demo/doc-{lid}.svg"))
    if fresh: return lid           # just added: no sawmill yet
    step(random.randint(2, 6))
    n_m = 1 if single else random.choice([1, 2, 2, 3]); mm = random.sample(M, n_m)
    guide = 1350 if cap == 35 else 1150
    allocs = []
    for j, mid in enumerate(mm):
        who = s1 if j == 0 else s2
        step(random.uniform(1, 4))       # the sawmill is added when the truck is there (its arrival time is recorded)
        a = one(who, "insert into public.load_allocations (load_id, sawmill_id) values (%s,%s) returning id", (lid, mid))
        allocs.append((a, mid))
        share = guide / n_m
        if random.random() < .35:      # piece tally (Mango): the database makes the Small / Medium / Large items
            step(.6)
            tid = one(who, "insert into public.load_tallies (allocation_id, wood_type, counts, change_reason) values (%s,'Mango',%s,'Piece tally from the paper sheet') returning id",
                      (a, json.dumps(tally_counts(share))))
            for ln, g in run("owner", "select id, size_grade from public.load_lines where tally_id=%s", (tid,)):
                run("owner", "insert into public.line_prices (line_id, rate, adjustment, change_reason) values (%s,%s,0,'From rate card')", (ln, card_rate(mid, "Country Wood", g, "CFT", start.date()) or 350))
            items = []
        elif random.random() < .15:
            items = [("Teak", "small", round(random.uniform(4, 9), 2), "Tons", None, None)]
        elif random.random() < .12:      # firewood: no Small / Medium / Large, the shape is written instead
            items = [("Firewood", None, round(random.uniform(5, 9), 2), "Tons", None, random.choice(["Round pieces", "Split pieces"]))]
        else:
            big = round(share * random.uniform(.55, .7))
            items = [("Country Wood", "large", big, "CFT", None, random.choice(['3" x 3" x 6\'', '4" x 4" x 7\'', None])),
                     (random.choice(["Country Wood", "Acacia", "Mango"]), random.choice(["medium", "small"]), round(share - big + random.uniform(-30, 20)), "CFT", None, None)]
            if random.random() < .25: items.append(("Country Wood", "small", random.choice([400, 600, 800]), "Pieces", None, None))
        for (w, g, q, u, pcs, dims) in items:
            step(.4)
            ln = one(who, "insert into public.load_lines (allocation_id, wood_type, size_grade, quantity, unit, dimensions, line_status) values (%s,%s,%s,%s,%s,%s,'loading') returning id",
                     (a, w, g, q, u, dims))
            r = 45 if u == "Pieces" else 2800 if w == "Firewood" else card_rate(mid, "Country Wood" if w == "Mango" else w, g, u, start.date())
            run("owner", "insert into public.line_prices (line_id, rate, adjustment, change_reason) values (%s,%s,%s,'From rate card')", (ln, r or 350, random.choice([0, 0, -500, 250])))
        if tgt < 3 and j == len(mm) - 1:
            return lid        # still loading at the last sawmill
        step(random.uniform(2, 5))
        run(who, "insert into public.load_files (load_id, allocation_id, kind, storage_path, file_name, mime_type) values (%s,%s,'Weigh slip',%s,'slip.jpg','image/svg+xml')", (lid, a, f"demo/kata-{lid}-{a}.svg"))
        run(who, "update public.load_lines set line_status='done', loaded_on=%s, change_reason=%s where allocation_id=%s", (CLOCK[0].date(), "Loading done at this sawmill", a))
        random.uniform(.2, 1.2)   # (was the slip net weight; kept so the sample stays the same)
        run(who, "update public.load_allocations set loading_done_at=%s, change_reason='Loading done, weigh slip taken' where id=%s", (CLOCK[0], a))
        run("owner", "insert into public.load_costs (load_id, allocation_id, cost_type, amount, paid_to, paid_on, change_reason) values (%s,%s,'Hamali / Loading',%s,'Loading gang',%s,'Paid loading gang')",
            (lid, a, random.choice([3000, 3500, 4000, 6000]), CLOCK[0].date()))
    step(.5); random.uniform(.2, 1.4)   # (was the kata net weight)
    run(s1, "update public.loads set truck_stage='loaded', change_reason='All sawmills loaded' where id=%s", (lid,))
    run("owner", "insert into public.load_costs (load_id, cost_type, amount, paid_to, paid_on, change_reason) values (%s,'Weighbridge Charges',%s,'Kata',%s,'Final kata')", (lid, random.choice([200, 250, 300]), CLOCK[0].date()))
    if tgt < 4: return lid
    step(random.randint(2, 6)); run("acc", "update public.loads set eway_bill_no=%s, change_reason='E-way bill generated' where id=%s", (str(random.randint(321000000000, 321999999999)), lid))
    step(1); run("owner", "update public.loads set truck_stage='in_transit', change_reason='Truck left with e-way bill' where id=%s", (lid,))   # staff stop at Loaded (3.12)
    if random.random() < .6:
        step(random.randint(20, 40)); run(s2, "select public.v2_post_note(%s,%s,false)", (lid, random.choice(["Driver called: crossed Nagpur", "Driver called: near Indore, 2 days more", "Truck at Hyderabad, tyre changed, moving"])))
        run("owner", "insert into public.load_costs (load_id, cost_type, amount, paid_on, change_reason) values (%s,'Toll',%s,%s,'Toll paid on the way')", (lid, random.choice([1800, 2400, 3100]), CLOCK[0].date()))
    if tgt < 5: return lid
    step(random.randint(40, 70)); random.choice(["owner", s1]); run("owner", "update public.loads set truck_stage='delivered' where id=%s", (lid,))   # staff stop at Loaded (3.12)
    for (a, mid) in allocs:
        if random.random() < .7:
            step(2); amt = one("acc", "select sum(amount) from public.v_lines where allocation_id=%s", (a,))
            run("acc", "insert into public.payments (load_id, party_kind, sawmill_id, amount, paid_on, mode, reference, change_reason) values (%s,'mill',%s,%s,%s,'bank',%s,'Sawmill paid after loading')",
                (lid, mid, amt, CLOCK[0].date(), f"UTR{random.randint(100000, 999999)}"))
    if bill is None: return lid
    step(random.randint(3, 20))
    qty = one("acc", "select cft_total from public.v_loads where id=%s", (lid,)) or 1
    inv_date = CLOCK[0].date() if bill != "overdue" else (CLOCK[0] - dt.timedelta(days=40)).date()
    run("acc", "insert into public.load_billing (load_id, invoice_no, invoice_date, sale_unit, sale_qty, sale_rate, sale_adjustment, gst_amount, change_reason) values (%s,%s,%s,'CFT',%s,%s,%s,0,'Bill made')",
        (lid, f"INV/26-27/{100 + lid}", inv_date, qty, random.choice([420, 425, 430, 440, 450]), random.choice([0, 0, -1000, -500])))
    total = one("acc", "select invoice_total from public.v_loads where id=%s", (lid,))
    if bill in ("part", "paid"):
        step(random.randint(24, 60)); first = float(total) if bill == "paid" else round(float(total) * random.choice([.4, .5, .6]), 0)
        run("acc", "insert into public.payments (load_id, party_kind, party_id, amount, paid_on, mode, reference, change_reason) values (%s,'buyer',%s,%s,%s,'bank',%s,'Payment received')",
            (lid, buyer, first, CLOCK[0].date(), f"UTR{random.randint(100000, 999999)}"))
    if target == "completed":     # the owner's last step, with his note
        step(random.randint(2, 8)); run("owner", "update public.loads set truck_stage='completed', change_reason=%s where id=%s", (random.choice(["All pieces received, approved", "Party confirmed count, approved", "Approved"]), lid))
    return lid


END = dt.datetime(2026, 11, 26, 10, 45, tzinfo=IST)
plan = []
plan += [("completed", "paid", d) for d in (1, 2, 3, 4, 5)]
plan += [("delivered", "part", d) for d in (4, 5, 6, 7)] + [("delivered", "overdue", 3)]
plan += [("delivered", "billed", d) for d in (9, 10, 11, 12, 13)]
plan += [("delivered", None, d) for d in (13, 14, 15, 16, 17)]
plan += [("in_transit", None, d) for d in (18, 19, 19, 20, 21, 21)]
plan += [("loaded", None, d) for d in (20, 21, 22, 22, 23)]
plan += [("under_loading", None, d) for d in (22, 23, 23, 24, 24, 25)]
plan += [("fresh", None, d) for d in (24, 24, 25, 25, 25)]   # trucks just added, no sawmill yet
plan += [("truck_fixed", None, d) for d in (24, 25, 25, 25, 26)]
plan += [("planning", None, d) for d in (25, 25, 26, 26, 26)]
plan.append(("cancel", None, 8))
plan.sort(key=lambda x: x[2])
for i, (stage, bill, day) in enumerate(plan):
    start = dt.datetime(2026, 11, day, random.randint(8, 11), random.choice([5, 20, 35, 50]), tzinfo=IST) if day < 26 else dt.datetime(2026, 11, 26, 8, 10 + i % 40, tzinfo=IST)
    build("planning" if stage == "cancel" else "under_loading" if stage == "fresh" else stage, start, bill, cancel=(stage == "cancel"), single=(i % 4 == 0),
          staff_registered=(i % 5 == 2 or stage == "fresh"), fresh=(stage == "fresh"))

# the last hour: two drivers' updates the owner and accountant have not seen yet (red flags in the demo)
at(END - dt.timedelta(minutes=50))
for lid, msg in zip([r[0] for r in conn.execute("select id from public.loads where truck_stage='in_transit' order by id desc limit 2").fetchall()],
                    ["Driver called: crossed Nagpur", "Driver called: unloading tomorrow morning"]):
    step(.2); run("suresh", "select public.v2_post_note(%s,%s,false)", (lid, msg))
late = conn.execute("select count(*) from public.activity where at > %s", (END,)).fetchone()[0]
conn.execute("update public.activity set at = %s - (random() * interval '40 minutes') where at > %s", (END, END))
for tbl, cols in STAMPED.items():
    for c in cols:
        if c != "at": conn.execute(f"update public.{tbl} set {c} = %s where {c} > %s", (END, END))
conn.execute("set session_replication_role = replica")     # moving sample timestamps is not a business change: no triggers
for c in ["reached_at", "loading_done_at"]:
    conn.execute(f"update public.load_allocations set {c} = %s where {c} > %s", (END, END))
conn.execute("set session_replication_role = origin")
for who, when in [("owner", "2026-11-25 20:30+05:30"), ("acc", "2026-11-25 19:00+05:30"), ("ravi", "2026-11-24 18:00+05:30")]:
    conn.execute("""insert into public.load_reviews (load_id, user_id, reviewed_at) select id, %s, %s from public.loads where created_at < %s
                    on conflict (load_id, user_id) do update set reviewed_at = greatest(public.load_reviews.reviewed_at, excluded.reviewed_at)""", (P[who], when, when))

# ---------------------------------------------------------------- attendance and daily updates (3.15)
# Staff and the accountant mark their own day (present / half day / absent), add the places they went and a day-end
# note; the owner marks holidays, sets weekly targets and corrects marks (overtime is the owner's). Sample marks are
# written straight into the tables with their own times (the live rule "today only" uses the real clock); the
# owner's corrections go through the real triggers so the change history is the real one.
DAY0, END_DAY = dt.date(2026, 11, 1), END.date()
ist_day = lambda ts: ts.astimezone(IST).date()
mills_by_id = dict(conn.execute("select id, name from public.sawmills").fetchall())
markers = [k for k in P if k not in ("owner", "kittu", "babu", "chinna")]   # Mill staff are on the supervisor's sheet, not here


def at_time(d, h, m): return dt.datetime(d.year, d.month, d.day, h, m, tzinfo=IST)


def raw(sql, params=()):
    conn.execute("set session_replication_role = replica")
    try: conn.execute(sql, params)
    finally: conn.execute("set session_replication_role = origin")


# places from the loads themselves: whoever added a sawmill to a truck was at that mill that day
visits = {}
for lid, mid, who, cat, done, veh in conn.execute("""select a.load_id, a.sawmill_id, a.created_by, a.created_at, a.loading_done_at, l.vehicle_no
                                                     from public.load_allocations a join public.loads l on l.id = a.load_id order by a.created_at""").fetchall():
    k = next((k for k, u in P.items() if u == str(who)), None)
    if k not in [n.lower() for n in staff_names]: continue
    d = ist_day(cat)
    if d > END_DAY or (k == "ravi" and d == END_DAY): continue
    work = f"Truck {veh}: started loading" + ("; loading finished, weigh slip uploaded" if done and ist_day(done) == d else "")
    visits.setdefault((k, d), []).append((mid, mills_by_id[mid], work, cat))
alloc_days = {}
for (k, d) in visits: alloc_days[d] = alloc_days.get(d, 0) + 1
weekdays = [DAY0 + dt.timedelta(days=i) for i in range(1, 21) if (DAY0 + dt.timedelta(days=i)).weekday() != 6]
HOL = min(weekdays, key=lambda d: (alloc_days.get(d, 0), d))
raw("insert into public.holidays (day, name, created_at, created_by) values (%s, 'Festival holiday', %s, %s)", (HOL, at_time(HOL - dt.timedelta(days=4), 18, 0), P["owner"]))

OTHER = [("Office", "Tally sheets and truck photos checked"), ("Weighbridge", "Collected weigh slips"), (None, "Checked stock for the next truck")]
HALF = ["Came after lunch", "Left early for bank work"]
ABSENT = ["Leave: family function", "Leave", "Village festival"]
DAYEND = ["Truck left at 6 pm", "Loading continues tomorrow", "All slips uploaded", "Waiting for the second mill"]
rows = []
d = DAY0
while d <= END_DAY:
    for k in markers:
        has_v = (k, d) in visits
        if d == END_DAY and k in ("ravi", "gopi"): continue          # not marked yet this morning
        if d == HOL and not has_v: continue
        if not has_v and d < END_DAY and random.random() < .012: continue   # a few days nobody marked (grey)
        r = random.random()
        mark = "present" if has_v or r < .84 else ("half" if r < .91 else "absent")
        if d == END_DAY: mark = "present"
        note = random.choice(HALF) if mark == "half" else (random.choice(ABSENT) if mark == "absent" else None)
        t = at_time(d, 8, 25) + dt.timedelta(minutes=random.randint(0, 95))
        if d == END_DAY: t = min(t, END - dt.timedelta(minutes=10))
        dn = random.choice(DAYEND) if has_v and d < END_DAY and random.random() < .35 else None
        rows.append((k, d, mark, note, dn, t))
        vs = visits.get((k, d), [])
        if not vs and mark != "absent" and k != "acc" and d < END_DAY and random.random() < .45:
            place, work = random.choice(OTHER)
            mid = None
            if place is None: mid = random.choice(list(mills_by_id)); place = mills_by_id[mid]
            vs = [(mid, place, work, at_time(d, 11, 0) + dt.timedelta(minutes=random.randint(0, 300)))]
        for mid, place, work, vt in vs:
            vt = max(vt, t + dt.timedelta(minutes=5))
            if vt > END: vt = END - dt.timedelta(minutes=3)
            raw("""insert into public.day_visits (person_id, day, sawmill_id, place, work, created_at, created_by, updated_at, updated_by)
                   values (%s,%s,%s,%s,%s,%s,%s,%s,%s)""", (P[k], d, mid, place, work, vt, P[k], vt, P[k]))
    d += dt.timedelta(days=1)
for k, d, mark, note, dn, t in rows:
    upd = at_time(d, 19, 30) if dn else t
    raw("""insert into public.attendance (person_id, day, mark, note, day_note, marked_at, created_by, updated_at, updated_by)
           values (%s,%s,%s,%s,%s,%s,%s,%s,%s)""", (P[k], d, mark, note, dn, t, P[k], upd, P[k]))

# the owner's targets for this week and last week
WS = END_DAY - dt.timedelta(days=(END_DAY.weekday() + 1) % 7)
for ws, k, tg in [(WS, "ravi", "Load 3 trucks from the Peddapuram mills"), (WS, "suresh", "Every weigh slip uploaded the same day"),
                  (WS, "prasad", "Visit Rajam mills and check stock"), (WS, "kiran", "Two trucks from Narsipatnam"),
                  (WS - dt.timedelta(days=7), "ravi", "Finish the Rajanagaram truck"), (WS - dt.timedelta(days=7), "suresh", "Collect pending weigh slips")]:
    raw("insert into public.weekly_targets (person_id, week_start, target, updated_at, updated_by) values (%s,%s,%s,%s,%s)",
        (P[k], ws, tg, at_time(ws, 9, 15), P["owner"]))


def owner_fix(sql, params, t):
    """An owner correction through the real triggers, then moved to its sample time."""
    run("owner", sql, params, t)
    raw("update public.attendance set updated_at = %s where updated_at > now() - interval '10 minutes'", (t,))
    raw("update public.attendance_history set at = %s where at > now() - interval '10 minutes'", (t,))


present = [(k, d) for k, d, m, *_ in rows if m == "present" and k != "acc" and d < END_DAY]
for k, d in random.sample([x for x in present if x[1] < WS], 5) + [("kiran", END_DAY - dt.timedelta(days=1))]:
    if not any(r[0] == k and r[1] == d and r[2] == "present" for r in rows): continue
    owner_fix("update public.attendance set overtime = true where person_id = %s and day = %s", (P[k], d), at_time(d, 21, 0))
fixd = WS + dt.timedelta(days=1)                       # Monday: someone marked absent, came after lunch; the owner corrected it next morning
fixk = next(k for k in ["suresh", "prasad", "naidu", "srinu", "raju"] if (k, fixd) not in visits and any(r[0] == k and r[1] == fixd for r in rows))
raw("update public.attendance set mark = 'absent', note = null where person_id = %s and day = %s", (P[fixk], fixd))
owner_fix("update public.attendance set mark = 'half', note = 'Came after lunch (owner corrected)' where person_id = %s and day = %s",
          (P[fixk], fixd), at_time(fixd + dt.timedelta(days=1), 9, 30))
print("attendance:", conn.execute("select mark, count(*) from public.attendance group by 1 order by 1").fetchall(),
      "visits:", conn.execute("select count(*) from public.day_visits").fetchone()[0], "holiday:", HOL,
      "history:", conn.execute("select count(*) from public.attendance_history").fetchone()[0])

# ---------------------------------------------------------------- the Mill side (3.16): our mill, its workers, the van and lorries, expenses
# All names, numbers and amounts are invented sample values. Entries are written with their own times (the live rule
# "today only" uses the real clock); the owner's correction goes through the real triggers so its history is real.
mrnd = random.Random(316)
# 3.18: our two mills from Krishna's sketch; each mill login is tied to its own mill
unit = conn.execute("insert into public.mill_units (name, place, created_at, created_by) values ('Sabbavaram Mill', 'Sabbavaram', '2026-10-30 10:30+05:30', %s) returning id", (P["owner"],)).fetchone()[0]
unit2 = conn.execute("insert into public.mill_units (name, place, created_at, created_by) values ('Ramachandrapuram Mill', 'Ramachandrapuram', '2026-10-30 10:35+05:30', %s) returning id", (P["owner"],)).fetchone()[0]
conn.execute("update public.profiles set mill_unit_id = %s where id in (%s, %s)", (unit, P["kittu"], P["babu"]))
conn.execute("update public.profiles set mill_unit_id = %s where id = %s", (unit2, P["chinna"]))
WORKERS = [("Ramu", "Sawyer"), ("Satyam", "Sawyer"), ("Lakshmi", "Helper"), ("Durga", "Helper"), ("Appa Rao", "Loader"), ("Nagesh", "Loader"), ("Venkatesh", "Machine operator"), ("Sita", "Helper")]
wid = {}
for n, w in WORKERS:
    wid[n] = conn.execute("insert into public.mill_workers (unit_id, name, work, created_at, created_by, updated_at, updated_by) values (%s,%s,%s,'2026-10-30 11:00+05:30',%s,'2026-10-30 11:00+05:30',%s) returning id",
                          (unit, n, w, P["kittu"], P["kittu"])).fetchone()[0]
MHALF = ["Came after lunch", "Left early"]; MABS = ["Leave: family function", "Leave", "Not well"]
d = DAY0
while d <= END_DAY:
    if d.weekday() != 6 and d != HOL:                      # the register's Sunday column is empty
        for n, _ in WORKERS:
            if d == END_DAY and n in ("Nagesh", "Sita"): continue          # not marked yet this morning
            r = mrnd.random(); mark = "present" if r < .86 else ("half" if r < .93 else "absent")
            ot = mark == "present" and mrnd.random() < .07
            note = mrnd.choice(MHALF) if mark == "half" else (mrnd.choice(MABS) if mark == "absent" else None)
            t = at_time(d, 8, 50) + dt.timedelta(minutes=mrnd.randint(0, 40))
            if d == END_DAY: t = min(t, END - dt.timedelta(minutes=20))
            raw("""insert into public.mill_attendance (worker_id, day, mark, overtime, note, marked_at, created_at, created_by, updated_at, updated_by)
                   values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", (wid[n], d, mark, ot, note, t, t, P["kittu"], t, P["kittu"]))
    d += dt.timedelta(days=1)
mfix = WS + dt.timedelta(days=1)
raw("update public.mill_attendance set mark='absent', note=null, overtime=false where worker_id=%s and day=%s", (wid["Satyam"], mfix))
run("owner", "update public.mill_attendance set mark='half', note='Came after lunch (owner corrected)' where worker_id=%s and day=%s", (wid["Satyam"], mfix), at_time(mfix + dt.timedelta(days=1), 9, 40))
raw("update public.mill_attendance set updated_at = %s where updated_at > now() - interval '10 minutes'", (at_time(mfix + dt.timedelta(days=1), 9, 40),))
raw("update public.mill_history set at = %s where at > now() - interval '10 minutes'", (at_time(mfix + dt.timedelta(days=1), 9, 40),))

VAN = conn.execute("""insert into public.vehicles (vehicle_no, kind, unit_id, keeper_id, status, created_at, created_by, updated_at, updated_by)
                      values ('AP05TJ4321', 'van', %s, %s, 'running', '2026-10-30 12:00+05:30', %s, '2026-10-30 12:00+05:30', %s) returning id""", (unit, P["babu"], P["owner"], P["owner"])).fetchone()[0]
LORRIES = [conn.execute("""insert into public.vehicles (vehicle_no, kind, unit_id, status, notes, created_at, created_by, updated_at, updated_by)
                           values (%s, 'lorry', %s, 'repair', %s, '2026-10-30 12:05+05:30', %s, '2026-10-30 12:05+05:30', %s) returning id""", (no, unit, note, P["owner"], P["owner"])).fetchone()[0]
           for no, note in [("AP05TB9988", "Engine work at the garage"), ("AP05TB9989", "New tyres, back on the road soon")]]
PLACES = ["Rajahmundry", "Kakinada", "Peddapuram", "Samalkot"] + [m for m in mills_by_id.values()][:6]
WHY = ["Planks to a buyer", "Brought logs", "Sawdust bags", "Spare parts for the saw", "3×2 pieces to a buyer"]
km = 48210.0
MILLX = [("Rope", 1, "pcs", 100), ("Diesel", 10, "L", 1000), ("Petrol", 3, "L", 360), ("Engine oil", 2, "L", 230), ("Saw blade sharpening", 1, "pcs", 450), ("Tea and snacks", None, None, 120)]
d = DAY0
def xins(day, kind, item, qty, unit_, amount, who, t, vehicle=None, note=None):
    raw("""insert into public.mill_expenses (day, kind, unit_id, vehicle_id, item, qty, qty_unit, amount, note, created_at, created_by, updated_at, updated_by)
           values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", (day, kind, unit, vehicle, item, qty, unit_, amount, note, t, P[who], t, P[who]))
while d <= END_DAY:
    work = d.weekday() != 6 and d != HOL
    if work:
        trips = 1 if d == END_DAY else mrnd.randint(1, 3)
        for i in range(trips):
            to = mrnd.choice(PLACES); run_km = mrnd.randint(18, 70)
            t = at_time(d, 8 + 3 * i, mrnd.randint(0, 50))
            if t > END: t = END - dt.timedelta(minutes=30)
            raw("""insert into public.vehicle_runs (vehicle_id, day, from_place, to_place, purpose, km_start, km_end, created_at, created_by, updated_at, updated_by)
                   values (%s,%s,'Sabbavaram Mill',%s,%s,%s,%s,%s,%s,%s,%s)""", (VAN, d, to, mrnd.choice(WHY), km, km + run_km, t, P["babu"], t, P["babu"]))
            km += run_km + mrnd.randint(0, 4)
        if d < END_DAY: xins(d, "driver", "Given to driver", None, None, mrnd.choice([300, 400, 500, 600]), "babu", at_time(d, 18, mrnd.randint(0, 40)), VAN)
    if (d - DAY0).days % 4 == 1 and d < END_DAY:
        l = mrnd.randint(20, 30); xins(d, "fuel", "Diesel", l, "L", l * 96, "owner", at_time(d, 19, 10), VAN)
    d += dt.timedelta(days=1)
xins(DAY0 + dt.timedelta(days=9), "repair", "Engine work", None, None, 18000, "owner", at_time(DAY0 + dt.timedelta(days=9), 17, 0), LORRIES[0])
xins(WS + dt.timedelta(days=2), "repair", "Two new tyres", 2, "pcs", 24000, "owner", at_time(WS + dt.timedelta(days=2), 16, 30), LORRIES[1])
xins(DAY0 + dt.timedelta(days=4), "monthly", "Power bill", None, None, 5400, "acc", at_time(DAY0 + dt.timedelta(days=4), 12, 0))
xins(DAY0 + dt.timedelta(days=4), "monthly", "Internet and phone", None, None, 799, "acc", at_time(DAY0 + dt.timedelta(days=4), 12, 5))
print("mill:", conn.execute("select count(*) from public.mill_attendance").fetchone()[0], "marks,", conn.execute("select count(*) from public.vehicle_runs").fetchone()[0], "trips,",
      conn.execute("select count(*), sum(amount) from public.mill_expenses").fetchone(), "expenses")


# ---------------------------------------------------------------- the Mills App day book (3.18): two mills, two weeks
# Invented sample values: wages, quantities, rates, suppliers and money. The real rules (same day, all five parts) are
# checked by the database for real entries; the sample is written with its own dates and times.
brnd = random.Random(318)
WAGE = {"Sawyer": (700, 150), "Machine operator": (650, 150), "Loader": (550, 100), "Helper": (450, 100)}
GRP = {"Sawyer": "Saw", "Machine operator": "Saw", "Loader": "Loading", "Helper": "Loading"}   # 3.19: pay-sheet groups (sample names)
for n, w in WORKERS:
    conn.execute("update public.mill_workers set daily_wage=%s, ot_amount=%s, grp=%s where id=%s", (*WAGE[w], GRP[w], wid[n]))
W2 = [("Sattibabu", "Sawyer"), ("Kanaka Rao", "Machine operator"), ("Mangamma", "Helper"), ("Yesu", "Loader"), ("Polaiah", "Helper")]
for n, w in W2:
    wid[n] = conn.execute("""insert into public.mill_workers (unit_id, name, work, daily_wage, ot_amount, created_at, created_by, updated_at, updated_by)
                             values (%s,%s,%s,%s,%s,'2026-10-30 11:05+05:30',%s,'2026-10-30 11:05+05:30',%s) returning id""", (unit2, n, w, *WAGE[w], P["chinna"], P["chinna"])).fetchone()[0]
SUP = {unit: [("Ramana (Gajuwaka)", "9849112201", "Gajuwaka"), ("Appanna", "9849112202", "Pendurthi"), ("Satyanarayana", None, "Sabbavaram")],
       unit2: [("Bhaskar", "9849112211", "Ramachandrapuram"), ("Koteswara Rao", None, "Mandapeta")]}
sid = {}
for u, lst in SUP.items():
    for n, ph, pl in lst:
        sid[n] = conn.execute("""insert into public.mill_suppliers (unit_id, name, phone, place, created_at, created_by, updated_at, updated_by)
                                 values (%s,%s,%s,%s,'2026-11-01 10:00+05:30',%s,'2026-11-01 10:00+05:30',%s) returning id""", (u, n, ph, pl, P["owner"], P["owner"])).fetchone()[0]
BOOK = {unit: {"keeper": "kittu", "workers": [n for n, _ in WORKERS], "cash": 60000, "missed": END_DAY - dt.timedelta(days=3)},
        unit2: {"keeper": "chinna", "workers": [n for n, _ in W2], "cash": 40000, "missed": END_DAY - dt.timedelta(days=5)}}
WOODS = ["Eucalyptus", "Casuarina", "Subabul", "Mango"]


def bins(table, cols, vals, who, t):
    cl = ",".join(cols + ["created_at", "created_by", "updated_at", "updated_by"])
    raw(f"insert into public.{table} ({cl}) values ({','.join(['%s'] * (len(cols) + 4))})", (*vals, t, P[who], t, P[who]))


START = END_DAY - dt.timedelta(days=13)
for u, B in BOOK.items():
    if u == unit2:   # the second mill's register before the book started (the first mill's was written above)
        d = DAY0
        while d < START:
            if d.weekday() != 6 and d != HOL:
                for n in B["workers"]:
                    r = brnd.random(); mark = "present" if r < .88 else ("half" if r < .94 else "absent")
                    t = at_time(d, 8, 55)
                    raw("""insert into public.mill_attendance (worker_id, day, mark, overtime, marked_at, created_at, created_by, updated_at, updated_by)
                           values (%s,%s,%s,false,%s,%s,%s,%s,%s)""", (wid[n], d, mark, t, t, P["chinna"], t, P["chinna"]))
            d += dt.timedelta(days=1)
    week_pay = 0.0
    sups = [n for n, _, _ in SUP[u]]
    first = sups[0]
    bins("mill_cash", ["unit_id", "day", "direction", "amount", "category", "supplier_id", "by_owner", "description"], [u, START, "out", 25000, "Advance to supplier", sid[first], True, "Advance for logs (owner paid)"], "owner", at_time(START, 9, 30))
    d = START
    while d <= END_DAY:
        k = B["keeper"]; sunday = d.weekday() == 6; today_ = d == END_DAY
        if sunday or d == HOL:
            if not (u == unit2 and d == START + dt.timedelta(days=7)):   # one Sunday not saved (it shows grey)
                bins("mill_days", ["unit_id", "day", "holiday", "note"], [u, d, True, None], k, at_time(d, 9, 0))
            d += dt.timedelta(days=1); continue
        if u == unit2 and d >= START:   # Ramachandrapuram's register (Sabbavaram's is above)
            for n in B["workers"]:
                if today_: continue
                r = brnd.random(); mark = "present" if r < .88 else ("half" if r < .94 else "absent"); ot = mark == "present" and brnd.random() < .08
                t = at_time(d, 8, 55)
                raw("""insert into public.mill_attendance (worker_id, day, mark, overtime, marked_at, created_at, created_by, updated_at, updated_by)
                       values (%s,%s,%s,%s,%s,%s,%s,%s,%s)""", (wid[n], d, mark, ot, t, t, P["chinna"], t, P["chinna"]))
        if u == unit2 and d == B["missed"]:   # a day nobody filled: red on the calendar
            raw("delete from public.mill_attendance where day=%s and worker_id = any(%s)", (d, [wid[n] for n in B["workers"]]))
            d += dt.timedelta(days=1); continue
        if d.weekday() == 0:
            bins("mill_cash", ["unit_id", "day", "direction", "amount", "category", "description"], [u, d, "in", B["cash"], "From owner", "Cash for the week"], k, at_time(d, 9, 15))
        parts = {"prod": 0, "in": 0, "out": 0, "cash": 0}
        for item, lo, hi, qu in ([("Planks 3 × 2", 80, 160, "CFT"), ("Battens 2 × 1", 30, 80, "CFT")] if u == unit else [("Planks 4 × 2", 60, 120, "CFT"), ("Rafters", 20, 60, "CFT")])[:1 if today_ else 2]:
            bins("mill_production", ["unit_id", "day", "item", "qty", "qty_unit"], [u, d, item, brnd.randint(lo, hi), qu], k, at_time(d, 17, 30) if not today_ else END - dt.timedelta(minutes=10)); parts["prod"] += 1
        if u == unit and not today_ and d.weekday() in (1, 4):   # 3.19: palaks as the register writes them: size, lengths × pieces, CFT (sample numbers, typed, not worked out)
            p6, p7, p8 = brnd.randint(50, 80), brnd.randint(50, 80), brnd.randint(40, 70)
            bins("mill_production", ["unit_id", "day", "item", "size", "lengths", "qty", "qty_unit"], [u, d, "Palaks", "2×2", json.dumps([{"d": "6 ft", "pcs": p6}, {"d": "7 ft", "pcs": p7}, {"d": "8 ft", "pcs": p8}]), None if d.weekday() == 1 else round(brnd.uniform(30, 45), 3), "CFT"], k, at_time(d, 17, 40))
        if not today_:
            for _ in range(brnd.choice([0, 1, 1, 2])):
                s_ = brnd.choice(sups); qty = brnd.randint(30, 90) * 100
                bins("mill_incoming", ["unit_id", "day", "vehicle_no", "supplier_id", "wood", "qty", "qty_unit", "rate", "permit_no"], [u, d, f"AP{brnd.randint(30, 39)}T{brnd.choice('ABCU')}{brnd.randint(1000, 9999)}", sid[s_], brnd.choice(WOODS), qty, "Kg",
                     None if d == END_DAY - dt.timedelta(days=2) else brnd.choice([5, 5.5, 6, 6.5]), brnd.choice([None, f"TP {brnd.randint(1000, 9999)}"])], k, at_time(d, 11, brnd.randint(0, 59))); parts["in"] += 1
            if brnd.random() < .5:
                tons = brnd.randint(2, 6)
                bins("mill_outgoing", ["unit_id", "day", "vehicle_no", "buyer", "item", "qty", "qty_unit", "amount_received"], [u, d, None, brnd.choice(["Village hotel", "Brick kiln", "Satyam (local)"]), "Firewood", tons, "Tons", tons * 2000], k, at_time(d, 15, 20)); parts["out"] += 1
            if d.weekday() in (2, 5):   # 3.19: sawn sizes sold by the lorry, at the owner's sale rate (sample rate)
                cft = round(brnd.uniform(90, 150), 4)
                bins("mill_outgoing", ["unit_id", "day", "vehicle_no", "buyer", "item", "qty", "qty_unit", "rate", "permit_no", "amount_received"], [u, d, f"OD10AD{brnd.randint(1000, 9999)}", "Odisha buyer", "Palaks" if u == unit else "Planks 4 × 2", cft, "CFT",
                     None if d == END_DAY - dt.timedelta(days=1) else 1100, f"B-{brnd.randint(100, 999)}", 0], k, at_time(d, 14, 40)); parts["out"] += 1
            for item, qty_, qu_, amt in brnd.sample([("Rope", 1, "Nos", 100), ("Diesel", 10, "L", 950), ("Engine oil", 2, "L", 230), ("Blade sharpening", None, None, 450), ("Grease", 1, "Kg", 180)], brnd.randint(1, 2)):
                bins("mill_cash", ["unit_id", "day", "direction", "amount", "category", "item", "qty", "qty_unit"], [u, d, "out", amt, "Expense", item, qty_, qu_], k, at_time(d, 13, brnd.randint(0, 59))); parts["cash"] += 1
            bins("mill_cash", ["unit_id", "day", "direction", "amount", "category", "description"], [u, d, "out", brnd.choice([60, 80, 100]), "Tea", None], k, at_time(d, 10, 30))
            if brnd.random() < .25:
                men, women = brnd.randint(2, 6), brnd.choice([0, 0, 1, 2])
                bins("mill_labour", ["unit_id", "day", "men", "women", "rate_men", "rate_women", "work", "amount"], [u, d, men, women, 600, 350 if women else None, "Unloading logs", men * 600 + women * 350], k, at_time(d, 16, 0))
                bins("mill_cash", ["unit_id", "day", "direction", "amount", "category", "description"], [u, d, "out", men * 600 + women * 350, "Outside labour", f"{men} men × ₹600" + (f" · {women} women × ₹350" if women else "") + " · Unloading logs"], k, at_time(d, 16, 1))
            if brnd.random() < .2:
                bins("mill_cash", ["unit_id", "day", "direction", "amount", "category", "supplier_id", "description"], [u, d, "out", brnd.choice([5000, 10000]), "Advance to supplier", sid[brnd.choice(sups)], "Advance"], k, at_time(d, 12, 10))
            if d.weekday() == 5:   # Saturday: the week's wages from the cash (half day = half, OT fixed)
                ws_ = d - dt.timedelta(days=6)
                pay = conn.execute("""select coalesce(sum(case a.mark when 'present' then w.daily_wage when 'half' then w.daily_wage / 2 else 0 end
                                                       + case when a.overtime then coalesce(w.ot_amount, 0) else 0 end), 0)
                                      from public.mill_attendance a join public.mill_workers w on w.id = a.worker_id
                                      where w.unit_id = %s and a.day between %s and %s""", (u, ws_, d)).fetchone()[0]
                bins("mill_cash", ["unit_id", "day", "direction", "amount", "category", "description"], [u, d, "out", pay, "Wages", "Workers' pay for the week"], k, at_time(d, 18, 0))
            if d != B["missed"]:
                note = brnd.choice([None, "Went to Anakapalli for saw blades", "Two loads came in; checked the weights", "Saw engine serviced", None])
                bins("mill_days", ["unit_id", "day", "holiday", "in_none", "out_none", "note"], [u, d, False, parts["in"] == 0, parts["out"] == 0, note], k, at_time(d, 18, 30))
        d += dt.timedelta(days=1)
# 3.19: the owner's stock values for the profit after stock (sample values)
for u, (v0, v1) in {unit: (240000, 265000), unit2: (180000, 172000)}.items():
    last_sat = END_DAY - dt.timedelta(days=(END_DAY.weekday() - 5) % 7 or 7)   # the last Saturday before the sample's last day
    for day_, val in [(last_sat - dt.timedelta(days=7), v0), (last_sat, v1)]:
        raw("insert into public.mill_stock (unit_id, day, value, note, created_by, updated_by) values (%s,%s,%s,%s,%s,%s)", (u, day_, val, "Logs and sawn sizes in the yard (owner's count)", P["owner"], P["owner"]))
# sawmills that give GST bills (owner only): one sample sawmill with CGST + SGST 18% on its last items
gm = conn.execute("select sawmill_id from public.load_lines group by 1 order by count(*) desc limit 1").fetchone()[0]
raw("insert into public.sawmill_tax (sawmill_id, gst_mode, gst_rate, updated_by) values (%s, 'cgst_sgst', 18, %s)", (gm, P["owner"]))
raw("""update public.line_prices p set gst_mode = 'cgst_sgst', gst_rate = 18 from public.load_lines l join public.loads x on x.id = l.load_id
       where l.id = p.line_id and l.sawmill_id = %s and x.load_date >= %s and p.rate is not null""", (gm, END_DAY - dt.timedelta(days=7)))
raw("update public.load_billing set gst_mode = 'none' where gst_amount = 0")
# freight paid to the transporter: by Aditya Traders, and on two loads partly by the party (sample)
for i, (lid, tr_, fr) in enumerate(conn.execute("""select l.id, l.transporter_id, sum(c.amount) from public.loads l join public.load_costs c on c.load_id = l.id and c.cost_type = 'Truck Freight'
                                                   where l.truck_stage in ('delivered', 'completed') and l.transporter_id is not null group by 1, 2 order by 1""").fetchall()):
    pd_ = conn.execute("select coalesce(max(paid_on), max(load_date)) from public.loads l left join public.payments p on p.load_id = l.id where l.id = %s", (lid,)).fetchone()[0]
    t = at_time(pd_, 17, 0)
    if i % 3 == 1:
        raw("insert into public.payments (load_id, party_kind, party_id, paid_by, amount, paid_on, mode, created_at, created_by, updated_at, updated_by) values (%s,'transporter',%s,'party',%s,%s,'cash',%s,%s,%s,%s)", (lid, tr_, round(float(fr) * .4), pd_, t, P["acc"], t, P["acc"]))
        raw("insert into public.payments (load_id, party_kind, party_id, paid_by, amount, paid_on, mode, created_at, created_by, updated_at, updated_by) values (%s,'transporter',%s,'us',%s,%s,'bank',%s,%s,%s,%s)", (lid, tr_, float(fr) - round(float(fr) * .4), pd_, t, P["acc"], t, P["acc"]))
    elif i % 3 == 0:
        raw("insert into public.payments (load_id, party_kind, party_id, paid_by, amount, paid_on, mode, created_at, created_by, updated_at, updated_by) values (%s,'transporter',%s,'us',%s,%s,'bank',%s,%s,%s,%s)", (lid, tr_, fr, pd_, t, P["acc"], t, P["acc"]))
print("mill book:", conn.execute("select unit_id, count(*) filter (where not holiday), count(*) filter (where holiday) from public.mill_days group by 1 order by 1").fetchall(),
      "cash in hand:", conn.execute("select unit_id, sum(case when direction='in' then amount else -amount end) from public.v_mill_cash where not by_owner group by 1 order by 1").fetchall())

tables = ["profiles", "sawmills", "sawmill_contacts", "parties", "app_settings", "wood_types", "expense_categories", "loads", "load_allocations", "load_tallies", "load_lines", "line_prices", "load_costs",
          "load_billing", "payments", "load_files", "sawmill_rates", "activity", "load_reviews",
          "attendance", "day_visits", "holidays", "weekly_targets", "attendance_history",
          "mill_units", "mill_workers", "mill_attendance", "vehicles", "vehicle_runs", "mill_expenses", "mill_history",
          "mill_suppliers", "mill_production", "mill_incoming", "mill_outgoing", "mill_cash", "mill_labour", "mill_days", "sawmill_tax", "mill_stock"]
data = {"generated": dt.datetime.now(IST).isoformat(), "now": END.isoformat(), "people": P, "tables": {}}
for t in tables:
    data["tables"][t] = conn.execute(f"select coalesce(json_agg(r order by 1), '[]') from (select * from public.{t}) r").fetchone()[0]
json.dump(data, open(OUT, "w"), ensure_ascii=False, separators=(",", ":"))
print("late activity squeezed:", late)
print("loads by stage:", conn.execute("select truck_stage, count(*) from public.loads group by 1 order by 1").fetchall())
with conn.cursor() as c:
    c.execute("set role authenticated"); c.execute("select set_config('request.jwt.claims', %s, false)", (json.dumps({"sub": P["owner"]}),))
    print("bill stages:", c.execute("select bill_stage, count(*) from public.v_loads group by 1 order by 1").fetchall())
    print("owner flags:", c.execute("select my_flag, count(*) from public.v_loads group by 1").fetchall())
    print("single-sawmill loads:", c.execute("select count(*) from public.v_loads where mills_count = 1").fetchone()[0])
    print("tallies:", c.execute("select count(*), sum(x.cft)::int from public.load_tallies t, lateral (select sum(cft) cft from public.v2_tally_totals(t.counts)) x").fetchone())
    c.execute("reset role")
print("activity rows:", conn.execute("select count(*) from public.activity").fetchone()[0], " size:", round(len(json.dumps(data)) / 1024), "KB")
