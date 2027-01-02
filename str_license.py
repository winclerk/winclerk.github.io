"""The Short-Term Rental License: one letter-size landscape page, the gold version of the Town's
liquor license (Luke's Canva template, Dec 31, 2026). Emailed with the approved application when a
Short Term Rental License is approved (licenses.py, "license_doc" in license_types.py); the Clerk
mails a formal copy with the Town seal stamped in the blank space at the bottom left.

Wording checked against Ordinance 2026-08 (adopted Nov 9, 2026 as the Accommodations Tax ordinance;
being renamed Short Term Rental Tax): authority Wis. Stat. 66.0615 (Section II), 4.5% tax (VI.A),
quarterly returns to the Treasurer (VI.B), owner and location specific, not transferable (VI.F),
calendar-year licenses that expire at 11:59 p.m. on December 31 (VI.G).

Town document rules (Luke): no box around the logo; the logo and the number box sit the same
distance from the header band's top, bottom and outer side (as on the Operator's License); 18 pt
between the header line and the first text; one footer band, no double line; every border matches.
Fonts: Electrolize and EB Garamond (forms/operator), IBM Plex Sans (forms/str). All SIL Open Font License.
"""
import io
import os
from PIL import Image
import license_card as lc

HERE = os.path.dirname(os.path.abspath(__file__))
PLEX = os.path.join(HERE, "forms", "str", "IBMPlexSans-Regular.ttf")

W, H = 792.0, 612.0
GOLD, SAND, TEAL, DARK, LIGHT, INK = "#A59664", "#B8AD88", "#00505A", "#193C3C", "#F2F5F5", "#1A1A1A"


def _cc(h):
    from reportlab.lib import colors
    return colors.HexColor(h)


def Y(t):
    return H - t            # positions below are measured from the top, like the template


def text_c(c, s, font, size, x, t, color):
    c.setFillColor(_cc(color)); c.setFont(font, size); c.drawCentredString(x, Y(t), s)


def draw(c, v):
    lc._fonts()
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.lib import colors
    from reportlab.lib.utils import ImageReader
    if "Plex" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("Plex", PLEX))
    c.setFillColor(_cc(LIGHT)); c.rect(0, 0, W, H, fill=1, stroke=0)
    # header: gold band, teal line under it
    HB = 96.0
    c.setFillColor(_cc(GOLD)); c.rect(0, Y(HB), W, HB, fill=1, stroke=0)
    c.setFillColor(_cc(TEAL)); c.rect(0, Y(HB + 3), W, 3, fill=1, stroke=0)
    # Same rule as the operator license (Luke, Dec 17-18): the logo and the number box sit the same
    # distance (GAP) from the band's top, bottom and outer side, measured to what you see: the logo's
    # visible artwork and the outside of the box's border. The band runs to the paper's edge here,
    # so GAP is 18 pt, the edge most printers can't print (the operator license uses 16 pt inside its margin).
    GAP = 18.0
    vis = HB - 2 * GAP
    lp = os.path.join(lc.ASSETS, "winchester-logo.png"); logo = ImageReader(lp); lw, lh = logo.getSize()
    with Image.open(lp) as im: bl, bt, br, bb = im.getchannel("A").getbbox()
    s = vis / (bb - bt)
    c.drawImage(logo, GAP - bl * s, Y(HB - GAP) - (lh - bb) * s, width=lw * s, height=lh * s, mask="auto")
    cx = 396
    text_c(c, "TOWN OF WINCHESTER · VILAS COUNTY · WISCONSIN", "Electrolize", 10.5, cx, 24, "#FFFFFF")
    text_c(c, "SHORT-TERM RENTAL LICENSE", "Electrolize", 28.5, cx, 59, "#FFFFFF")
    text_c(c, "Issued under Ordinance 2026-08 and Wisconsin Statutes § 66.0615",
           "Electrolize", 10.5, cx, 81, "#FFFFFF")
    # number box (where the liquor license shows its class)
    bw = 1.5; box_w = 110.0
    bx1 = W - GAP - bw / 2; bx0 = bx1 - box_w            # path; the border adds bw/2 outside it
    bt0 = GAP + bw / 2; bt1 = HB - GAP - bw / 2
    c.setFillColor(_cc(LIGHT)); c.setStrokeColor(_cc(TEAL)); c.setLineWidth(bw)
    c.rect(bx0, Y(bt1), bx1 - bx0, bt1 - bt0, fill=1, stroke=1)
    bcx = (bx0 + bx1) / 2
    text_c(c, "LICENSE NO.", "Electrolize", 10, bcx, bt0 + 14, GOLD)
    num, ns = lc._fit(c, v["number"], "Electrolize", 22, bx1 - bx0 - 12)
    text_c(c, num, "Electrolize", ns, bcx, bt0 + 38, GOLD)
    text_c(c, f"LICENSE YEAR {v['ends'].year}", "Electrolize", 9, bcx, bt1 - 6, GOLD)

    # what the license grants: 18 pt under the header line (Luke, Dec 31)
    body = ("The Town of Winchester, Vilas County, Wisconsin, pursuant to Town of Winchester Ordinance 2026-08, "
            "Short Term Rental Tax, and Wisconsin Statutes § 66.0615, hereby grants this Short-Term Rental License "
            "for the property described herein. This license is specific to the owner and location named below and "
            "is not transferable. The license holder shall collect the 4.5% Short Term Rental Tax and file quarterly "
            "returns with the Town Treasurer, subject to all applicable provisions of Wisconsin law and the "
            "ordinances of the Town of Winchester.")
    bs, lead = 12.5, 15.0
    lines = lc._wrap(c, body, "Garamond", bs, 720)
    t = HB + 3 + 18 + 10                          # baseline of the first line: cap tops sit 18 pt under the line
    c.setFillColor(_cc(INK)); c.setFont("Garamond", bs)
    for ln in lines:
        c.drawCentredString(cx, Y(t), ln); t += lead
    # property name band
    b0 = t + 4; b1 = b0 + 86
    c.setFillColor(_cc(SAND)); c.rect(0, Y(b1), W, b1 - b0, fill=1, stroke=0)
    c.setStrokeColor(_cc(DARK)); c.setLineWidth(1.5)
    c.line(0, Y(b0), W, Y(b0)); c.line(0, Y(b1), W, Y(b1))
    c.setFillColor(_cc("#FFFFFF")); c.setFont("Electrolize", 11.5); c.drawString(19, Y(b0 + 22), "LICENSED PROPERTY")
    pn, ps = lc._fit(c, v["property"], "Garamond-Bold", 26, W - 40, floor=14)
    c.setFont("Garamond-Bold", ps); c.drawString(19, Y(b0 + 62), pn)

    # 2 x 2 grid, every cell outlined the same way
    g0 = b1 + 22; rh = 86.0; mid = 396.0
    cells = [
        (0, 0, "LICENSE HOLDER", [v["holder"]], False),
        (1, 0, "PROPERTY ADDRESS", v["address"], True),
        (0, 1, "AUTHORIZED USE", ["Short-term rental of the property", "for fewer than 30 consecutive days"], True),
        (1, 1, "LICENSE PERIOD", [f"{lc._long(v['issued'])} – {lc._long(v['ends'])}"], False),
    ]
    for col, row, label, vals, teal in cells:
        x0 = 0.5 + col * mid; w = mid - 1; top = g0 + row * rh
        c.setFillColor(_cc(TEAL if teal else LIGHT)); c.setStrokeColor(_cc(TEAL)); c.setLineWidth(1)
        c.rect(x0, Y(top + rh), w, rh, fill=1, stroke=1)
        fg = "#FFFFFF" if teal else INK
        c.setFillColor(_cc(fg)); c.setFont("Electrolize", 11.5); c.drawString(x0 + 18, Y(top + 24), label)
        size = 22 if len(vals) == 1 else 20
        for vv in vals:
            _, s2 = lc._fit(c, vv, "Garamond-Bold", size, w - 36, floor=13); size = min(size, s2)
        c.setFont("Garamond-Bold", size)
        n = len(vals); base = top + rh - (18 if n == 1 else 14) - (n - 1) * (size + 3)
        for i, vv in enumerate(vals):
            s3, _ = lc._fit(c, vv, "Garamond-Bold", size, w - 36, floor=size)
            c.drawString(x0 + 18, Y(base + i * (size + 3)), s3)

    # bottom lines, left to right: date issued, Town Treasurer (signed), license fee (Luke, Dec 31)
    sl = g0 + 2 * rh + 80
    # Short date line, long signature line, short fee line, ending 24 pt from the right edge; the
    # bottom left (edge to 202 pt) stays blank for the Town seal (Luke, Dec 31).
    def line(x0, x1, label, sub, value=None):
        cxl = (x0 + x1) / 2
        c.setStrokeColor(_cc(INK)); c.setLineWidth(1); c.line(x0, Y(sl), x1, Y(sl))
        text_c(c, label, "Electrolize", 10.5, cxl, sl + 13, INK)
        if sub: text_c(c, sub, "Plex", 8.5, cxl, sl + 25, INK)
        if value:                                   # bigger, like the grid's values (Luke, Dec 31)
            val, vs = lc._fit(c, value, "Garamond-Bold", 21, x1 - x0 - 4, floor=15)
            text_c(c, val, "Garamond-Bold", vs, cxl, sl - 7, INK)
    line(202, 348, "DATE ISSUED", None, lc._long(v["issued"]))
    line(378, 628, "TOWN TREASURER", "Town of Winchester")
    line(662, 768, "LICENSE FEE PAID", None, f"${v['fee']}")
    L2, lw_ = (378 + 628) / 2, 250.0
    if v.get("treasurer_sig"):
        img = ImageReader(io.BytesIO(v["treasurer_sig"])); iw, ih = img.getSize()
        hh = 46.0; ww = min(lw_, hh * iw / ih); hd = ww * ih / iw
        base = 0.96                                   # where John's writing sits on the line (from his picture)
        c.drawImage(img, L2 - ww / 2, Y(sl) - (1 - base) * hd, width=ww, height=hd, mask="auto")

    # footer: one gold band (Treasurer contact for Short Term Rental, Luke Dec 31)
    c.setFillColor(_cc(GOLD)); c.rect(0, 0, W, 15, fill=1, stroke=0)
    c.setFillColor(_cc("#FFFFFF")); c.setFont("Plex", 7)
    c.drawString(30, 5, "Town Treasurer · 7228 CTH W, Winchester, WI 54557 · John@winchester.wi.gov · winchesterwi.com · 608-772-2671")
    c.drawRightString(W - 30, 5, f"Not transferable. Expires at 11:59 p.m. on December 31, {v['ends'].year}.")


def short_term_rental_license(v):
    """v: number, holder, property, address (list of 1 or 2 lines), issued, ends (dates), fee (text,
       no $), treasurer_sig (PNG bytes or None). Returns the PDF as bytes."""
    from reportlab.pdfgen import canvas
    out = io.BytesIO()
    c = canvas.Canvas(out, pagesize=(W, H))
    c.setTitle(f"Short-Term Rental License {v['number']}")
    c.setAuthor("Town of Winchester")
    draw(c, v)
    c.showPage()
    c.save()
    return out.getvalue()
