"""Shared settings for the tests and the demo builder. Override with environment variables."""
import os, pathlib, subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]
DSN = os.environ.get("TT_DSN", "host=/tmp port=54329 user=postgres dbname=aditya")
CHROME = os.environ.get("TT_CHROME", "/usr/bin/google-chrome")
VENDOR = pathlib.Path(os.environ.get("TT_VENDOR", ROOT / "tests" / "vendor"))   # filled by tests/fetch_vendor.sh
SBJS = str(VENDOR / "supabase.js")
XLSX = str(VENDOR / "exceljs.min.js")   # the Excel tool (ExcelJS 4.4.0 since 3.26); any other CDN file in the tests is served this
JSPDF = str(VENDOR / "jspdf.umd.min.js")
AUTOT = str(VENDOR / "jspdf.plugin.autotable.min.js")
APP = str(ROOT / "app" / "index.html")
WORKBOOK = str(ROOT / "tests" / "db" / "workbook_tally_counts.json")
SLIP_IMG = str(ROOT / "demo" / "test_assets" / "sample_slip.png")
DRIVER_IMG = str(ROOT / "demo" / "test_assets" / "sample_driver.png")


def reset_db():
    """Fresh database with the final schema (tests/reset_db.sh)."""
    subprocess.run(["bash", str(ROOT / "tests" / "reset_db.sh")], check=True, capture_output=True)


def xl_table(ws, header_row=5):
    """A template-style sheet (3.26): title rows, then the heading row, the rows, and maybe a Total row.
    Returns (headings, rows without the Total row). Open the file with data_only=True to read formula results."""
    hdr = [c.value for c in ws[header_row]]
    while hdr and hdr[-1] is None: hdr.pop()
    rows = []
    for r in ws.iter_rows(min_row=header_row + 1, values_only=True):
        r = list(r[:len(hdr)])
        if all(v is None for v in r) or (isinstance(r[0], str) and (r[0] == "Total" or r[0].startswith("Closing balance"))): break
        rows.append(r)
    return hdr, rows
