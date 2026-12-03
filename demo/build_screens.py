"""Makes the README pictures (docs/screenshots/) from the demo screenshots.
Run test_demo.py and build_guide.py first (they write shots/*.png and the PDF page picture)."""
import os
from PIL import Image, ImageDraw, ImageFilter, ImageOps

HERE = os.path.dirname(os.path.abspath(__file__))
SHOTS = os.path.join(HERE, "shots")
DOCS = os.path.join(HERE, "..", "docs", "screenshots")
os.makedirs(DOCS, exist_ok=True)

PHONE = {   # README picture  <-  demo screenshot
    "owner-dashboard": "02_owner_home_tiles", "owner-freight": "40_owner_money_on_truck", "owner-rate-cards": "15_rates",
    "owner-rate-history": "15b_rates_history", "owner-rate": "40b_owner_rate_on_item", "owner-expenses": "14_expenses",
    "accountant-billing": "31_accountant_billing", "accountant-history": "42b_accountant_red_history",
    "accountant-red-flags": "30_accountant_sees_staff_change", "completed-note": "45_completed_note",
    "staff-home": "20_staff_home", "staff-register-photo": "21_register_missing_photo", "add-sawmill": "21b_add_sawmill",
    "staff-sawmills": "22_staff_sawmills", "staff-weigh-slips": "23_weigh_slips", "staff-pdf-button": "25_staff_pdf_button",
    "staff-send-update": "26_staff_send_update", "staff-next-step": "21c_staff_next_step", "add-wood-item": "22a_add_wood_item", "tally-size": "27b_tally_small_only", "tally-grid": "28_tally_grid",
    "tally-summary": "29_tally_summary", "load-with-tally": "30_load_with_tally",
    "staff-mills": "20b_staff_mills", "mill-history": "17b_mill_history",
}
for out, src in PHONE.items():
    im = Image.open(os.path.join(SHOTS, src + ".png")).convert("RGB")
    im.resize((540, round(im.height * 540 / im.width)), Image.LANCZOS).save(os.path.join(DOCS, out + ".jpg"), quality=84, optimize=True)

# First page of the staff PDF (build_guide.py renders it to 50_staff_pdf_page.png): keep the printed part.
pdf = Image.open(os.path.join(SHOTS, "50_staff_pdf_page.png")).convert("RGB")
top = pdf.crop((0, 0, pdf.width, int(pdf.height * .8)))
box = ImageOps.invert(top.convert("L")).point(lambda v: 255 if v > 20 else 0).getbbox()
pdf = pdf.crop((max(0, box[0] - 30), max(0, box[1] - 30), min(pdf.width, box[2] + 30), min(pdf.height, box[3] + 40)))
pdf.resize((900, round(pdf.height * 900 / pdf.width)), Image.LANCZOS).save(os.path.join(DOCS, "staff-pdf.jpg"), quality=84, optimize=True)

# Hero: four phone screens side by side.
W, H, PW, PH, GAP, TOP, R = 1596, 851, 360, 779, 28, 36, 26
hero = Image.new("RGB", (W, H), (244, 241, 236))
x0 = (W - 4 * PW - 3 * GAP) // 2
for i, src in enumerate(["01_owner_home", "21_register_missing_photo", "28_tally_grid", "23_weigh_slips"]):
    ph = Image.open(os.path.join(SHOTS, src + ".png")).convert("RGB")
    if src.startswith("21_"): ph = ph.crop((11, 48, 769, 1688))   # drop the half-scrolled demo bar
    ph = ph.resize((PW, PH), Image.LANCZOS)
    x = x0 + i * (PW + GAP)
    shadow = Image.new("L", (W, H), 0)
    ImageDraw.Draw(shadow).rounded_rectangle((x + 2, TOP + 8, x + PW + 2, TOP + PH + 8), R, fill=70)
    hero.paste((205, 197, 186), (0, 0), shadow.filter(ImageFilter.GaussianBlur(10)))
    mask = Image.new("L", (PW, PH), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, PW - 1, PH - 1), R, fill=255)
    hero.paste(ph, (x, TOP), mask)
hero.save(os.path.join(DOCS, "hero.png"), optimize=True)
print("README pictures:", len(PHONE) + 2)
