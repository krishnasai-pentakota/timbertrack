"""Click-everything check (QA, 4 Dec 2026).

Fills the local test database with the full demo sample (every stage, money, attendance, the Mill side), then signs in
as each kind of login and, on every screen that login can reach:
  - opens the screen and notes JavaScript errors, failed server calls, words like "undefined", "NaN" or "Invalid Date"
    on the page, and a page wider than the phone;
  - taps every button and tappable box once (one of each kind per screen) and notes what happened: a new screen,
    a form, a download, a file picker, a message, a change on the page, or NOTHING (a dead control).
Forms that open are cancelled; "Are you sure?" questions are answered No, so nothing is deleted.
Writes the findings to qa_report.json and prints a summary. Local test values only (localhost, fake Supabase stand-in).
"""
import json, os, re, subprocess, sys, time, hashlib
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import psycopg
from playwright.sync_api import sync_playwright
from config import DSN, SBJS, XLSX, JSPDF, AUTOT, CHROME, ROOT

PORT = 8781; BASE = f"http://127.0.0.1:{PORT}/app/"
TRY_OK = True
ONLY = sys.argv[1:] or None
subprocess.run([sys.executable, str(ROOT / "demo" / "make_sample.py")], check=True, capture_output=True)   # reset + full sample
conn = psycopg.connect(DSN, autocommit=True)
# one more Mill login with Mill entries only (no sheet, no vehicle)
conn.execute("insert into auth.users (instance_id,id,aud,role,email) values ('00000000-0000-0000-0000-000000000000','d0000000-0000-0000-0000-000000000099','authenticated','authenticated','9848000099@staff.adityatraders.in')")
conn.execute("update public.profiles set full_name='Gopal', role='mill', phone='9848000099', active=true, perm_mill=true, mill_unit_id=(select id from public.mill_units where name='Ramachandrapuram Mill') where id='d0000000-0000-0000-0000-000000000099'")
users = {e: [i, "qa-test-pass"] for i, e in conn.execute("select id::text, email from public.profiles")}
json.dump(users, open("/tmp/qa_users.json", "w"))
ROLES = [("owner", "owner@adityatraders.demo"), ("accountant", "accounts@adityatraders.demo"), ("staff", "9848000001@staff.adityatraders.in"),
         ("supervisor", "9848000011@staff.adityatraders.in"), ("van", "9848000012@staff.adityatraders.in"), ("millclerk", "9848000099@staff.adityatraders.in"),
         ("supervisor2", "9848000013@staff.adityatraders.in")]
ROUTES = ["#/", "#/loads", "#/updates", "#/mills", "#/parties", "#/day", "#/attendance", "#/more", "#/team", "#/settings", "#/export", "#/expenses", "#/rates",
          "#/register", "#/new", "#/m", "#/m/att", "#/m/veh", "#/m/exp", "#/m/sum", "#/m/setup"]
# one load in every stage, one party of each kind and one sawmill's history: screens that look different by stage or kind
FORCED = [f"#/load/{i}" for _, i in conn.execute("select distinct on (truck_stage) truck_stage, id from public.loads order by truck_stage, id desc")]
FORCED += [f"#/party/{k}/{i}" for k, i in conn.execute("select distinct on (kind) kind, id from public.parties order by kind, id")]
FORCED += [f"#/party/mill/{conn.execute('select min(id) from public.sawmills').fetchone()[0]}", f"#/mill/{conn.execute('select min(id) from public.sawmills').fetchone()[0]}"]
# 3.18: each mill's book: month, today, an earlier saved day, the week's pay, suppliers (and one supplier), cash book
for u, in conn.execute("select id from public.mill_units order by id").fetchall():
    d0 = conn.execute("select max(day)::text from public.mill_days where unit_id=%s and not holiday", (u,)).fetchone()[0]
    s0 = conn.execute("select min(id) from public.mill_suppliers where unit_id=%s", (u,)).fetchone()[0]
    FORCED += [f"#/m/u/{u}", f"#/m/u/{u}/d/{conn.execute('select public.v2_today()::text').fetchone()[0]}", f"#/m/u/{u}/week", f"#/m/u/{u}/sup", f"#/m/u/{u}/cash"] + ([f"#/m/u/{u}/d/{d0}"] if d0 else []) + ([f"#/m/u/{u}/sup/{s0}"] if s0 else [])
SKIP_TEXT = re.compile(r"^(Sign out|Reset)$|Block|Approve", re.I)
BAD_WORDS = re.compile(r"\bundefined\b|\bNaN\b|Invalid Date|\[object Object\]|\bnull\b")
CLICKABLE = """() => {
  const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== 'hidden' && !e.closest('.hidden'); };
  const els = [...document.querySelectorAll('#app button, #app [role=button], #app .chip, #app [data-cell], #app [data-wcell], #app .tile[data-goto], #app [data-load], #nav a, #backBtn')]
    .filter(e => vis(e) && !e.disabled);
  return els.map((e, i) => {
    const data = [...e.attributes].filter(a => a.name.startsWith('data-') || a.name === 'id').map(a => a.name).sort().join(',');
    const txt = (e.innerText || e.getAttribute('aria-label') || '').replace(/\\s+/g, ' ').replace(/[0-9₹,.]+/g, '#').trim().slice(0, 40);
    return {i, cur: e.getAttribute('aria-current') === 'page' || e.getAttribute('aria-pressed') === 'true' || e.getAttribute('aria-selected') === 'true', sig: e.tagName + '|' + data + '|' + txt, text: (e.innerText || e.getAttribute('aria-label') || '').replace(/\\s+/g, ' ').trim().slice(0, 50)};
  });
}"""
pattern = lambda h: re.sub(r"/[0-9a-f-]{36}", "/:uuid", re.sub(r"/\d+", "/:id", re.sub(r"\d{4}-\d{2}-\d{2}", ":date", h)))   # 3.18: one mill day page stands for all days
report = {}
subprocess.run("pkill -f 'fake_supabase.py 8781'", shell=True)
srv = subprocess.Popen([sys.executable, str(ROOT / "tests" / "e2e" / "fake_supabase.py"), str(PORT)], env={**os.environ, "FAKE_SB_USERS": "/tmp/qa_users.json"},
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(1.5)


def cdn(route):
    u = route.request.url
    route.fulfill(path=SBJS if "jsdelivr" in u else JSPDF if "jspdf.umd" in u else AUTOT if "autotable" in u else XLSX, content_type="text/javascript")


with sync_playwright() as p:
    br = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
    for role, email in ROLES:
        if ONLY and role not in ONLY: continue
        R = report[role] = {"pages": {}, "issues": []}
        ctx = br.new_context(viewport={"width": 390, "height": 844}, accept_downloads=True)
        pg = ctx.new_page()
        pg.route("https://cdn.jsdelivr.net/**", cdn); pg.route("https://cdnjs.cloudflare.com/**", cdn)
        pg.route("https://fonts.googleapis.com/**", lambda r: r.fulfill(body="", content_type="text/css"))
        ev = {"err": [], "bad": [], "dialog": [], "download": 0, "chooser": 0, "popup": 0}
        pg.on("pageerror", lambda e: ev["err"].append("JS: " + str(e)[:200]))
        pg.on("console", lambda m: ev["err"].append("console: " + m.text[:200]) if m.type == "error" and "Failed to load resource" not in m.text else None)
        pg.on("response", lambda r: ev["bad"].append(f"{r.status} {r.request.method} {r.url.split(':' + str(PORT))[-1][:120]}")
              if r.status >= 400 and f":{PORT}/" in r.url and "/storage/" not in r.url else None)
        pg.on("dialog", lambda d: (ev["dialog"].append(d.message[:80]), d.dismiss()))
        pg.on("download", lambda d: ev.__setitem__("download", ev["download"] + 1))
        pg.on("filechooser", lambda f: ev.__setitem__("chooser", ev["chooser"] + 1))
        ctx.on("page", lambda np: (ev.__setitem__("popup", ev["popup"] + 1), np.close()))
        pg.goto(BASE); pg.click(f"[data-pick='{'mill' if role in ('supervisor', 'van', 'millclerk', 'supervisor2') else 'loads'}']"); pg.fill("#lUser", email); pg.fill("#lPw", "qa-test-pass"); pg.click("#lBtn"); pg.wait_for_selector("#nav:not(.hidden)", timeout=15000)

        def settle():
            for _ in range(30):
                pg.wait_for_timeout(150)
                if not pg.locator("#app .empty:has-text('Loading')").count() and not pg.locator("#upList:has-text('Loading')").count(): break
            pg.wait_for_timeout(250)

        def open_page(h):
            pg.goto(BASE + h); settle()

        queue, seen_pat, clicked = list(ROUTES) + list(FORCED), {}, set()
        while queue:
            h = queue.pop(0); pat = pattern(h)
            if h not in FORCED and seen_pat.get(pat, 0) >= (2 if ":id" in pat or ":uuid" in pat else 1): continue
            if h in FORCED and h in R["pages"]: continue
            seen_pat[pat] = seen_pat.get(pat, 0) + 1
            ev["err"].clear(); ev["bad"].clear()
            open_page(h)
            final = pg.url.split("/app/")[-1] or "#/"
            info = R["pages"].setdefault(h, {"landed": final, "issues": [], "controls": []})
            if pattern(final) != pat and final != h:
                info["redirect"] = final
                if pattern(final) in seen_pat: continue
            body = pg.locator("#app").inner_text()
            for m in set(BAD_WORDS.findall(body)): info["issues"].append(f"page shows the word '{m}'")
            if pg.evaluate("document.documentElement.scrollWidth > innerWidth + 2"): info["issues"].append(f"page wider than the phone ({pg.evaluate('document.documentElement.scrollWidth')} px)")
            if ev["err"]: info["issues"] += ["on open: " + x for x in ev["err"]]
            if ev["bad"]: info["issues"] += ["on open, server said " + x for x in ev["bad"]]
            for a in pg.eval_on_selector_all("a[href^='#/']", "els => els.map(e => e.getAttribute('href'))"):
                if pattern(a) not in seen_pat or (seen_pat[pattern(a)] < 2 and (":id" in pattern(a) or ":uuid" in pattern(a))): queue.append(a)
            ctrls = pg.evaluate(CLICKABLE)
            todo = []
            for c in ctrls:
                key = pattern(final) + "§" + c["sig"]
                if key in clicked or SKIP_TEXT.search(c["text"] or ""): continue
                clicked.add(key); todo.append(c)
            for c in todo:
                if (pg.url.split("/app/")[-1] or "#/") != final or pg.locator(".sheetbg").count(): open_page(final)
                cur = pg.evaluate(CLICKABLE); target = next((x for x in cur if x["sig"] == c["sig"]), None)
                if not target: continue
                ev["err"].clear(); ev["bad"].clear(); ev["dialog"].clear(); d0, f0, p0 = ev["download"], ev["chooser"], ev["popup"]
                pg.evaluate("document.querySelectorAll('.toast').forEach(t => t.remove())")
                before = pg.evaluate("[location.hash, document.getElementById('app').innerHTML.length, document.getElementById('app').innerHTML.slice(0, 4000), document.querySelectorAll('.toast').length]")
                try:
                    pg.evaluate("""(sig) => { const f = """ + CLICKABLE + """; const all = [...document.querySelectorAll('#app button, #app [role=button], #app .chip, #app [data-cell], #app [data-wcell], #app .tile[data-goto], #app [data-load], #nav a, #backBtn')]
                        .filter(e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== 'hidden' && !e.closest('.hidden') && !e.disabled; });
                        const list = f(); const k = list.findIndex(x => x.sig === sig); all[k].setAttribute('data-qa-target', '1'); }""", c["sig"])
                    pg.locator("[data-qa-target]").first.click(timeout=4000)
                except Exception as e:
                    info["controls"].append({"control": c["text"], "result": "COULD NOT TAP: " + str(e).split("\n")[0][:120]}); continue
                pg.wait_for_timeout(900)
                after = pg.evaluate("[location.hash, document.getElementById('app').innerHTML.length, document.getElementById('app').innerHTML.slice(0, 4000), document.querySelectorAll('.toast').length]")
                sheet = pg.locator(".sheet h2").all_inner_texts() if pg.locator(".sheet").count() else []
                toast = pg.locator(".toast").all_inner_texts()
                eff = []
                if after[0] != before[0]: eff.append("opens " + after[0])
                if sheet: eff.append("form: " + " / ".join(sheet))
                if ev["dialog"]: eff.append("asks: " + ev["dialog"][0])
                if ev["download"] > d0: eff.append("download")
                if ev["chooser"] > f0: eff.append("file picker")
                if ev["popup"] > p0: eff.append("opens another app/page")
                if toast: eff.append("message: " + toast[-1][:70])
                if not eff and (after[1] != before[1] or after[2] != before[2]): eff.append("page changes")
                res = {"control": c["text"] or c["sig"], "result": "; ".join(eff) or ("already selected (fine)" if target.get("cur") else "NOTHING HAPPENS")}
                if after[0] != before[0] and pattern(after[0]) not in seen_pat: queue.append(after[0])
                if ev["err"]: res["errors"] = ev["err"][:3]
                if ev["bad"]: res["server"] = ev["bad"][:3]
                info["controls"].append(res)
                if pg.locator(".sheetbg").count() and TRY_OK:
                    # press the form's main button once with what is filled in, to see that it saves or explains what is missing
                    ev["err"].clear(); ev["bad"].clear(); pg.evaluate("document.querySelectorAll('.toast').forEach(t => t.remove())")
                    try:
                        pg.click("#sheetOk", timeout=2000); pg.wait_for_timeout(1000)
                        msg = pg.locator("#sheetErr").inner_text() if pg.locator(".sheetbg #sheetErr").count() else ""
                        t2 = pg.locator(".toast").all_inner_texts()
                        res["ok"] = ("stays open: " + msg) if msg else ("message: " + t2[-1][:70]) if t2 else ("next form: " + " / ".join(pg.locator(".sheet h2").all_inner_texts())) if pg.locator(".sheet").count() else "closes"
                        if ev["err"]: res["ok_errors"] = ev["err"][:3]
                        if ev["bad"]: res["ok_server"] = ev["bad"][:3]
                    except Exception as e:
                        res["ok"] = "COULD NOT PRESS: " + str(e).split("\n")[0][:100]
                if pg.locator(".sheetbg").count():
                    try: pg.click("#sheetCancel", timeout=2000)
                    except Exception: pass
                pg.evaluate("document.querySelectorAll('[data-qa-target]').forEach(e => e.removeAttribute('data-qa-target'))")
        ctx.close()
        print(f"{role}: {len(R['pages'])} screens, {sum(len(v['controls']) for v in R['pages'].values())} controls tapped", flush=True)
    br.close()
srv.terminate()
json.dump(report, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "qa_report.json"), "w"), indent=1, ensure_ascii=False)
# summary: everything that is not plainly working
for role, R in report.items():
    print(f"\n===== {role}")
    for h, info in R["pages"].items():
        probs = list(info["issues"]) + [f"[{c['control']}] {c['result']}" + (f" -> OK: {c['ok']}" if c.get("ok") else "") + "".join(f"  {k.upper()} {c[k]}" for k in ("errors", "server", "ok_errors", "ok_server") if c.get(k))
                                        for c in info["controls"] if c["result"].startswith(("NOTHING", "COULD")) or any(c.get(k) for k in ("errors", "server", "ok_errors", "ok_server"))
                                        or str(c.get("ok", "")).startswith("COULD") or re.search(r"permission|denied|violates|error|not allowed|could not", str(c.get("ok", "")) + c["result"], re.I)]
        if probs: print(f"  {h} -> {info['landed']}" + "".join("\n     - " + x for x in probs))
