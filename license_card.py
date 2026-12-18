"""The Operator's License sheet: one letter-size landscape page with the employer copy on
the left and two wallet-size employee copies on the right (turned on their side, with
dashed lines to perforate along), plus a second page with the backs of the wallet cards
(renewal date and a QR code to the online form). Print both pages on one sheet,
double-sided, flipping on the short edge.

Nothing on the sheet is smaller than 10 pt (Luke, Dec 17 2026).
The look follows Luke's Canva template (2027_OpLic_Template): dark teal header, gold
accents, Electrolize labels and EB Garamond values. Fonts are SIL Open Font License.
"""
import io
from PIL import Image
import os
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "forms", "operator")

W, H = 792.0, 612.0                    # letter, landscape
MARGIN = 18.0                          # most office printers can't print the outer 1/4"
CARD_W, CARD_H = 243.0, 153.0          # a credit card: 3.375" x 2.125"
MIN_PT = 10.0
CARD_MIN_PT = 8.0                      # Luke: wallet cards may go down to 8pt

DARK = "#193C3C"
TEAL = "#00505A"
GOLD = "#A59664"
LIGHT = "#F2F5F5"
INK = "#1F2A2A"

# the two wallet cards, turned on their side, flush with the top, bottom and right edges of
# the page so only three cuts free them: one down the left of the column and one across
# under the top card and over the bottom card (Luke perforates by hand).
CARD_X = W - CARD_H                                # left edge of the column (cards are 153 wide here)
CARDS = [(CARD_X, H - CARD_W), (CARD_X, 0.0)]      # (x, y) bottom-left of each slot
EMP_RIGHT = CARD_X - MARGIN                        # same white space as the left margin
# where the bottom of the Clerk's handwriting sits in the signature picture, measured from
# its top (0.60 = 60% of the way down); this row is put on the signature line, and the
# loops below it hang over the line (Luke, Dec 18, 2026)
SIG_BASELINE = 0.60
SAFE = 18.0                                        # card art stays this far from any paper edge,
                                                   # since most printers leave the outer 1/4" blank


def _fonts():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    for name, f in (("Electrolize", "Electrolize-Regular"), ("Garamond", "EBGaramond-Regular"),
                    ("Garamond-Bold", "EBGaramond-Bold")):
        if name not in pdfmetrics.getRegisteredFontNames():
            # the font files may be named .ttf or .bin (a download can rename them)
            paths = [os.path.join(ASSETS, f + ext) for ext in (".ttf", ".bin")]
            path = next((x for x in paths if os.path.exists(x)), paths[0])
            pdfmetrics.registerFont(TTFont(name, path))


def _fit(c, text, font, size, max_w, floor=MIN_PT):
    """Largest size from `size` down to `floor` that fits; then trims with an ellipsis."""
    while size > floor and c.stringWidth(text, font, size) > max_w:
        size -= 0.5
    if c.stringWidth(text, font, size) > max_w:
        while text and c.stringWidth(text + "…", font, size) > max_w:
            text = text[:-1]
        text = text.rstrip() + "…"
    return text, size


def _wrap(c, text, font, size, max_w):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if c.stringWidth(t, font, size) <= max_w:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _long(d):
    return f"{d.strftime('%B')} {d.day}, {d.year}"


def _short(d):
    m = {1: "Jan.", 2: "Feb.", 3: "March", 4: "April", 5: "May", 6: "June", 7: "July", 8: "Aug.",
         9: "Sept.", 10: "Oct.", 11: "Nov.", 12: "Dec."}[d.month]
    return f"{m} {d.day}, {d.year}"


def _ornament(c, cx, y, half):
    from reportlab.lib import colors
    c.setStrokeColor(colors.HexColor(GOLD))
    c.setFillColor(colors.HexColor(GOLD))
    c.setLineWidth(1.4)
    c.line(cx - half, y, cx + half, y)
    for x in (cx - half, cx + half):
        p = c.beginPath()
        p.moveTo(x - 4, y); p.lineTo(x, y + 4); p.lineTo(x + 4, y); p.lineTo(x, y - 4); p.close()
        c.drawPath(p, fill=1, stroke=0)


def _qr(c, url, x, y, size, border=3):
    """QR code in town colors: dark-teal finder squares, mid-teal modules, a thin gold frame.
       Both teals are dark on white, so phones read it like a black code."""
    from reportlab.lib import colors
    from reportlab.graphics.barcode import qrencoder
    qr = qrencoder.QRCode(None, qrencoder.QRErrorCorrectLevel.M)
    qr.addData(url)
    qr.make()
    n = qr.getModuleCount()
    box = size / (n + 2 * border)
    def finder(r, k):
        return (r < 7 and k < 7) or (r < 7 and k >= n - 7) or (r >= n - 7 and k < 7)
    for r, row in enumerate(qr.modules):
        for k, dark in enumerate(row):
            if dark:
                c.setFillColor(colors.HexColor(DARK if finder(r, k) else TEAL))
                # a hair of overlap so neighbouring squares print as one solid block
                c.rect(x + (k + border) * box, y + size - (r + border + 1) * box,
                       box + 0.05, box + 0.05, fill=1, stroke=0)
    c.setStrokeColor(colors.HexColor(GOLD)); c.setLineWidth(1.2)
    c.rect(x, y, size, size, fill=0, stroke=1)


def employer_copy(c, v):
    from reportlab.lib import colors
    from reportlab.lib.utils import ImageReader
    L, R = MARGIN, EMP_RIGHT
    width = R - L
    top = H - MARGIN

    # header band
    hb = 96.0
    c.setFillColor(colors.HexColor(DARK))
    c.rect(L, top - hb, width, hb, fill=1, stroke=0)
    logo = ImageReader(os.path.join(ASSETS, "winchester-logo.png"))
    lw, lh = logo.getSize()
    # Luke: the logo and the number box sit the same distance (gap) from the band's top,
    # bottom and outer side. Measured to what you see: the logo's visible artwork and the
    # outside of the box's gold border.
    gap = 16.0
    band_y = top - hb
    vis = hb - 2 * gap                                  # visible height of logo and box
    with Image.open(os.path.join(ASSETS, "winchester-logo.png")) as im:
        bl, bt, br, bb = im.getchannel("A").getbbox()   # visible artwork inside the PNG
    s = vis / (bb - bt)                                 # points per pixel
    lw2 = (br - bl) * s                                 # visible logo width
    c.drawImage(logo, L + gap - bl * s, band_y + gap - (lh - bb) * s,
                width=lw * s, height=lh * s, mask="auto")
    bw = 1.5                                            # gold border width
    box_w, box_h = 96.0, vis - bw                       # path size; border adds bw/2 each side
    bx, by = R - gap - bw / 2 - box_w, band_y + gap + bw / 2
    c.setFillColor(colors.HexColor(TEAL)); c.setStrokeColor(colors.HexColor(GOLD)); c.setLineWidth(bw)
    c.rect(bx, by, box_w, box_h, fill=1, stroke=1)
    c.setFillColor(colors.HexColor(GOLD)); c.setFont("Electrolize", 10)
    c.drawCentredString(bx + box_w / 2, by + box_h - 18, "LICENSE NO.")
    num, ns = _fit(c, v["number"], "Electrolize", 20, box_w - 10)
    c.setFillColor(colors.white); c.setFont("Electrolize", ns)
    c.drawCentredString(bx + box_w / 2, by + 15, num)
    mid_l, mid_r = L + gap + lw2 + 10, bx - bw / 2 - 10
    cx = (mid_l + mid_r) / 2
    c.setFillColor(colors.HexColor(GOLD)); c.setFont("Electrolize", 10)
    c.drawCentredString(cx, top - 26, "TOWN OF WINCHESTER · VILAS COUNTY · WISCONSIN")
    t, ts = _fit(c, "OPERATOR'S LICENSE", "Electrolize", 28, mid_r - mid_l)
    c.setFillColor(colors.white); c.setFont("Electrolize", ts)
    c.drawCentredString(cx, top - 58, t)
    c.setFillColor(colors.HexColor(GOLD)); c.setFont("Electrolize", 10)
    c.drawCentredString(cx, top - 80, "Issued under Wisconsin Statutes §§ 125.17, 125.32, and 125.68")
    c.setStrokeColor(colors.HexColor(GOLD)); c.setLineWidth(2)
    c.line(L, top - hb - 1, R, top - hb - 1)

    # the three facts
    y = top - hb - 14
    rows = [
        [("NAME OF LICENSE HOLDER", v["name"], 1.0)],
        [("AUTHORIZED PREMISES", v["premises"], 1.0)],
        [("LICENSE VALIDITY PERIOD", f"{_long(v['issued'])} – {_long(v['ends'])}", 0.72),
         ("LICENSE FEE PAID", f"${v['fee']}", 0.28)],
    ]
    rh = 54.0
    for i, row in enumerate(rows):
        x = L
        for label, value, frac in row:
            w = width * frac
            c.setFillColor(colors.HexColor(LIGHT if i % 2 == 0 else "#FFFFFF"))
            c.setStrokeColor(colors.HexColor(GOLD)); c.setLineWidth(1)
            c.rect(x, y - rh, w, rh, fill=1, stroke=1)
            c.setFillColor(colors.HexColor(TEAL)); c.setFont("Electrolize", 10)
            c.drawString(x + 12, y - 18, label)
            val, vs = _fit(c, value, "Garamond-Bold", 22, w - 24, floor=12)
            c.setFillColor(colors.HexColor(DARK)); c.setFont("Garamond-Bold", vs)
            c.drawString(x + 12, y - 43, val)
            if label == "AUTHORIZED PREMISES":
                addr = ", ".join(a for a in (v.get("premises_street", ""), v.get("premises_city", "")) if a)
                if addr:
                    ax = x + 12 + c.stringWidth(val, "Garamond-Bold", vs) + 14
                    a, asz = _fit(c, addr, "Garamond", 15, x + w - 12 - ax)
                    c.setFont("Garamond", asz)
                    c.drawString(ax, y - 43, a)
            x += w
        y -= rh

    # the license wording (Luke's, with the fee actually paid), centered in the space
    # between the facts and the signature lines
    body = ("The Town of Winchester, County of Vilas, Wisconsin, has upon application duly made, granted, "
            "and authorized the issuance of an Operator's License to the named applicant. The said applicant "
            f"has paid to the treasurer the sum of ${v['fee']} as required by local ordinances and has complied "
            "with all requirements necessary for obtaining a license. Now therefore, an Operator's License, "
            "pursuant to Section 125.32(2) and 125.68(2) of the Wisconsin Statutes, and local ordinances, is "
            "hereby issued to said applicant.")
    bs, lead = 13.0, 17.0
    lines = _wrap(c, body, "Garamond", bs, width - 60)
    foot_h = 24.0
    y -= 35                                          # Luke: wording sits lower (5pt Dec 17, 10pt more Dec 18)
    _ornament(c, (L + R) / 2, y, 70)
    y -= 24
    c.setFillColor(colors.HexColor(INK)); c.setFont("Garamond", bs)
    for line in lines:
        c.drawCentredString((L + R) / 2, y, line)
        y -= lead
    y -= 1
    _ornament(c, (L + R) / 2, y, 70)

    # left to right: blank space for the Town seal, the date issued, the Clerk's signature
    base = MARGIN + foot_h + 36
    line_w = 150.0
    sx1 = R - 24
    sx0 = sx1 - line_w
    dx0 = sx0 - 48 - line_w                      # the date line, left of the signature
    # everything left of dx0 (and above the footer, below the wording) stays blank for the seal
    c.setStrokeColor(colors.HexColor(DARK)); c.setLineWidth(1)
    c.line(dx0, base, dx0 + line_w, base)
    c.setFillColor(colors.HexColor(DARK)); c.setFont("Garamond-Bold", 15)
    c.drawCentredString(dx0 + line_w / 2, base + 6, _long(v["issued"]))
    c.setFont("Electrolize", 10)
    c.drawCentredString(dx0 + line_w / 2, base - 13, "DATE ISSUED")
    c.line(sx0, base, sx1, base)
    c.setFillColor(colors.HexColor(DARK))
    c.drawCentredString((sx0 + sx1) / 2, base - 13, "TOWN CLERK")
    c.setFillColor(colors.HexColor(GOLD))
    c.drawCentredString((sx0 + sx1) / 2, base - 26, "Town of Winchester")
    if v.get("signature_png"):
        # Luke (Dec 18): bigger, with most of the writing just above the line and the big
        # loop crossing the line and part of "TOWN CLERK". Drawn last so the ink sits on top.
        img = ImageReader(io.BytesIO(v["signature_png"]))
        iw, ih = img.getSize()
        hh = 67.5                                # Luke (Dec 18): 25% bigger again (54 -> 67.5)
        ww = min(line_w + 20, hh * iw / ih)
        hd = ww * ih / iw
        c.drawImage(img, (sx0 + sx1 - ww) / 2, base + 1 - (1 - SIG_BASELINE) * hd,
                    width=ww, height=hd, mask="auto")

    # footer band
    c.setFillColor(colors.HexColor(TEAL))
    c.rect(L, MARGIN, width, foot_h, fill=1, stroke=0)
    c.setFillColor(colors.white)
    t, ts = _fit(c, "7228 CTH W, WINCHESTER, WI 54557 · CLERK@WINCHESTER.WI.GOV · 715-686-2123",
                 "Electrolize", 10, width - 120)
    c.setFont("Electrolize", ts)
    c.drawString(L + 10, MARGIN + 8, t)
    c.setFillColor(colors.HexColor(GOLD))
    c.drawRightString(R - 10, MARGIN + 8, "EMPLOYER COPY")


def _card_front(c, v):
    """Drawn in the card's own upright coordinates, (0,0) to (243,153). Both short ends and
       the bottom edge can land on the edge of the paper, so the art stays SAFE away from
       them; only the top edge (toward the employer copy) is inside the page."""
    from reportlab.lib import colors
    from reportlab.lib.utils import ImageReader
    x0, x1 = SAFE, CARD_W - SAFE
    hb = 40.0
    hy = CARD_H - hb
    c.setFillColor(colors.HexColor(DARK))            # square corners, the card's full width
    c.rect(0, hy, CARD_W, hb, fill=1, stroke=0)
    logo = ImageReader(os.path.join(ASSETS, "winchester-logo.png"))
    lw, lh = logo.getSize()
    h2 = 28.0
    c.drawImage(logo, x0, hy + 6, width=h2 * lw / lh, height=h2, mask="auto")
    tcx = (x0 + h2 * lw / lh + x1) / 2              # Luke (Dec 18): a little left, centered between the
                                                    # logo and the right safe line, not the card's edge
    c.setFillColor(colors.white); c.setFont("Electrolize", 13)
    c.drawCentredString(tcx, hy + 22, "OPERATOR'S LICENSE")
    c.setFillColor(colors.HexColor(GOLD)); c.setFont("Electrolize", 10)
    c.drawCentredString(tcx, hy + 9, "Town of Winchester, WI")
    y = hy - 13
    c.setFillColor(colors.HexColor(TEAL)); c.setFont("Electrolize", 10)
    c.drawString(x0, y, "NAME")
    c.drawRightString(x1, y, "NO. " + v["number"])
    fee = f"FEE PAID ${v['fee']}"                    # under the license number
    c.drawRightString(x1, y - 13, fee)
    fee_w = c.stringWidth(fee, "Electrolize", 10)
    name, ns = _fit(c, v["name"], "Garamond-Bold", 12, x1 - x0 - fee_w - 8, floor=CARD_MIN_PT)
    c.setFillColor(colors.HexColor(DARK)); c.setFont("Garamond-Bold", ns)
    c.drawString(x0, y - 14, name)                   # close under the NAME label
    vx = x0 + 60
    # premises: business, then street, then the town line
    c.setFillColor(colors.HexColor(TEAL)); c.setFont("Electrolize", 10)
    c.drawString(x0, 66, "PREMISES")
    val, vs = _fit(c, v["premises"], "Garamond-Bold", 12, x1 - vx, floor=CARD_MIN_PT)
    c.setFillColor(colors.HexColor(DARK)); c.setFont("Garamond-Bold", vs)
    c.drawString(vx, 66, val)
    for yy, line in ((53, v.get("premises_street", "")), (40, v.get("premises_city", ""))):
        if line:
            val, vs = _fit(c, line, "Garamond", 11.5, x1 - vx, floor=CARD_MIN_PT)
            c.setFont("Garamond", vs)
            c.drawString(vx, yy, val)
    c.setFillColor(colors.HexColor(TEAL)); c.setFont("Electrolize", 10)
    c.drawString(x0, 24, "VALID")
    val, vs = _fit(c, f"{_short(v['issued'])} – {_short(v['ends'])}", "Garamond-Bold", 12, x1 - vx, floor=CARD_MIN_PT)
    c.setFillColor(colors.HexColor(DARK)); c.setFont("Garamond-Bold", vs)
    c.drawString(vx, 24, val)


def _card_back(c, v):
    """Card top (y=153) is the cut edge toward the middle of the sheet; the bottom edge and
       both short ends can land on the paper edge, so the art stays SAFE from them."""
    from reportlab.lib import colors
    x0, x1 = SAFE, CARD_W - SAFE
    q = 82.0
    qx, qy = x1 - q, CARD_H - 12 - q
    url = (v.get("renew_url") or "").strip()
    if url:
        _qr(c, url, qx, qy, q)
        max_w = qx - x0 - 14                 # clear space between the words and the code
        how = f"Scan to apply online for your {v['next_period']} license."
    else:                                    # no online form address set yet: no code
        max_w = x1 - x0
        how = f"Contact the Town Clerk to apply for your {v['next_period']} license."
    y = CARD_H - 28
    c.setFillColor(colors.HexColor(TEAL)); c.setFont("Electrolize", 12)
    c.drawString(x0, y, "RENEW BY")
    y -= 17
    c.setFillColor(colors.HexColor(DARK)); c.setFont("Garamond-Bold", 15)
    c.drawString(x0, y, _short(v["ends"]))
    y -= 16
    c.setFillColor(colors.HexColor(INK)); c.setFont("Garamond", 11)
    for line in _wrap(c, how, "Garamond", 11, max_w):
        c.drawString(x0, y, line)
        y -= 12.5
    # contact lines along the bottom, under a gold rule, clear of the code
    c.setStrokeColor(colors.HexColor(GOLD)); c.setLineWidth(0.8)
    c.line(x0, 50, x1, 50)
    c.setFillColor(colors.HexColor(TEAL)); c.setFont("Electrolize", 10)
    c.drawString(x0, 35, "Town Clerk · 715-686-2123")
    c.drawString(x0, 22, "clerk@winchester.wi.gov")


def _strip_note(c):
    """The scrap strip between the two cards, turned like the cards: a note on the spare."""
    from reportlab.lib import colors
    sw, sh = H - 2 * CARD_W, CARD_H              # 126 along the page, 153 across the column
    c.saveState()
    c.translate(CARD_X + CARD_H, CARD_W); c.rotate(90)
    cx = sw / 2
    # Luke (Dec 18): "tear here" with arrows pointing at the perforated edge (the card tops)
    c.setFillColor(colors.HexColor(TEAL)); c.setFont("Electrolize", 10)
    ty = sh - 16
    c.drawCentredString(cx, ty, "TEAR HERE")
    tw = c.stringWidth("TEAR HERE", "Electrolize", 10)
    for ax in (cx - tw / 2 - 12, cx + tw / 2 + 12):
        _arrow_up(c, ax, ty - 2, sh - 4)
    y = sh - 44
    c.setFillColor(colors.HexColor(TEAL)); c.setFont("Electrolize", 11)
    c.drawCentredString(cx, y, "EMPLOYEE COPIES")
    y -= 22
    c.setFillColor(colors.HexColor(INK)); c.setFont("Garamond", 12)
    for line in ("Keep one card", "in your wallet.", "The other is a spare."):
        c.drawCentredString(cx, y, line)
        y -= 15
    c.restoreState()


def _arrow_up(c, x, y0, y1):
    """A thin arrow from y0 up to y1 at x, in the current (rotated) coordinates."""
    from reportlab.lib import colors
    c.setStrokeColor(colors.HexColor(TEAL)); c.setFillColor(colors.HexColor(TEAL)); c.setLineWidth(1.2)
    c.line(x, y0, x, y1 - 5)
    p = c.beginPath(); p.moveTo(x, y1); p.lineTo(x - 3.5, y1 - 6); p.lineTo(x + 3.5, y1 - 6); p.close()
    c.drawPath(p, fill=1, stroke=0)


def _scissors(c, x, y):
    """A small pair of scissors centered on a cut line at (x, y) in the strip's (rotated)
       coordinates, blades pointing up the line toward the employer copy. The caller clips
       it to the strip, so only the half on the middle block shows (Luke, Dec 18)."""
    from reportlab.lib import colors
    c.saveState()
    c.translate(x, y); c.rotate(180); c.translate(-x, -y)       # blades toward the full license
    c.setFillColor(colors.white); c.rect(x - 6, y - 11, 12, 22, fill=1, stroke=0)
    c.setStrokeColor(colors.HexColor(DARK)); c.setFillColor(colors.HexColor(DARK)); c.setLineWidth(1.1)
    for k in (-1, 1):
        c.circle(x + k * 3.1, y + 6.6, 2.5, stroke=1, fill=0)          # finger rings
        p = c.beginPath()                                                # blade: ring to tip, crossing at the pivot
        p.moveTo(x + k * 2.2, y + 4.2)
        p.lineTo(x + k * 0.4, y + 4.4)
        p.curveTo(x - k * 0.6, y - 1, x - k * 1.8, y - 5, x - k * 1.4, y - 10)
        p.curveTo(x - k * 0.6, y - 6, x + k * 1.6, y - 1, x + k * 2.2, y + 4.2)
        p.close()
        c.drawPath(p, fill=1, stroke=0)
    c.setFillColor(colors.white); c.circle(x, y + 0.6, 0.7, stroke=0, fill=1)   # pivot
    c.restoreState()


def _cut_marks(c):
    """Luke (Dec 18): half scissors on the two cuts across the card column, on the middle
       block only, in the blank space under its note, pointing toward the employer copy."""
    sw, sh = H - 2 * CARD_W, CARD_H
    c.saveState()
    c.translate(CARD_X + CARD_H, CARD_W); c.rotate(90)
    clip = c.beginPath(); clip.rect(0, 0, sw, sh)              # nothing on the cards themselves
    c.clipPath(clip, stroke=0, fill=0)
    for sx in (0.0, sw):
        _scissors(c, sx, 32)                                    # the blank space under the note
    c.restoreState()


def _cut_lines(c):
    """Dashed guides for the three cuts: down the left of the card column, and across it
       under the top card and over the bottom card."""
    from reportlab.lib import colors
    c.setStrokeColor(colors.HexColor("#C4C8C8")); c.setLineWidth(0.75); c.setDash(4, 3)
    c.line(CARD_X, 0, CARD_X, H)
    c.line(CARD_X, H - CARD_W, W, H - CARD_W)
    c.line(CARD_X, CARD_W, W, CARD_W)
    c.setDash()


def _place(c, x, y, draw, v, rot):
    """Draw a 243x153 card turned on its side into the 153x243 slot at (x, y)."""
    c.saveState()
    if rot == 90:                         # card top toward the left edge of the sheet
        c.translate(x + CARD_H, y); c.rotate(90)
    else:                                 # card top toward the right edge of the sheet
        c.translate(x, y + CARD_W); c.rotate(-90)
    draw(c, v)
    c.restoreState()


def operator_sheet(v):
    """v: number, name, premises (business), premises_street, premises_city, issued (date),
          ends (date), fee ('11.67'),
          next_period ('2027-28'), renew_url, signature_png (bytes or None), clerk_name."""
    from reportlab.pdfgen import canvas
    _fonts()
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(W, H))
    c.setTitle(f"Operator's License {v['number']}")
    c.setAuthor("Town of Winchester")
    employer_copy(c, v)
    for x, y in CARDS:
        _place(c, x, y, _card_front, v, 90)
    _strip_note(c)
    _cut_lines(c)
    _cut_marks(c)
    c.showPage()
    # backs: double-sided, flip on short edge, so each back sits at the mirrored spot
    for x, y in CARDS:
        bx = W - x - CARD_H
        _place(c, bx, y, _card_back, v, -90)
    c.showPage()
    c.save()
    return buf.getvalue()
