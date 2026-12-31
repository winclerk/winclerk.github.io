#!/usr/bin/env python3
"""
paper_forms.py: builds the Town's printable license and permit applications.

Makes six fillable PDFs in forms/paper/:
  - Dog-License-Application.pdf
  - Operator-License-Application.pdf
  - Accommodations-Permit-Application.pdf
  - Short-Term-Rental-Tax-Quarterly-Return.pdf (was Accommodations-Tax-Quarterly-Return.pdf; its online form isn't
    live yet, so no QR code)
  - Driveway-Permit-Application.pdf (same questions as the Driveway tab at winchesterwi.com/permits)
  - Public-Records-Request.pdf (same questions as the online records request form)

They ask everything the online forms ask, in the paper design Luke picked on
December 19, 2026 (Claude Doc "Paper application design choices"):
logo and title with a centered year box, a "Before you send this form" checklist,
a grid of cells with 10pt bold labels, "(required)" spelled out, Electrolize headings
with a thin line above, choice cards where a choice has a description line and
larger boxes for simple ones, guided boxes for dates, phones and ZIP codes, a fee
table, signature with printed name and date, the things people fill in on the front
(continuing on the back if needed), reference text and an office-use box on the back,
teal and gold accents light enough to copy cleanly, a footer with a QR code to the
online form, and boxes that can be typed into before printing.

Fees come from the same settings the license scripts use (FEES in dog_licenses.py,
LICENSE_TYPES in license_types.py), and the year printed in the corner box is worked
out from today's date, so the forms stay current on their own. The GitHub Action
.github/workflows/paper_forms.yml runs this when those files change and on the 1st
of each month, and commits the PDFs only when they changed. No Claude, no API keys.

Run it yourself:  pip install reportlab  then  python paper_forms.py
Test another date: PAPER_FORMS_DATE=2027-07-01 python paper_forms.py --out /tmp/x
"""

import argparse
import ast
import os
import sys
from datetime import date

from reportlab.graphics import renderPDF
from reportlab.graphics.barcode import qr
from reportlab.graphics.shapes import Drawing
from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

ROOT = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(ROOT, "forms", "operator")
OUT_DIR = os.path.join(ROOT, "forms", "paper")
sys.path.insert(0, ROOT)
from license_types import LICENSE_TYPES  # noqa: E402  (plain settings, no other imports)

REVISED = "December 2026"          # change when the questions or layout change
OFFICE = "7228 County Hwy W, Winchester, WI 54557"
PHONE = "715-686-2123"
EMAIL = "clerk@winchester.wi.gov"
PAYEE = "the Town of Winchester"

TEAL, MID, GOLD = HexColor("#193C3C"), HexColor("#00505A"), HexColor("#7F7245")
TAN, TANLINE = HexColor("#F5F2EC"), HexColor("#DDD4C2")
LINE, RULE = HexColor("#7F8F8F"), HexColor("#B9C4C4")
INK, SUB = HexColor("#1C1C1C"), HexColor("#4D5C5C")
OFFBG = HexColor("#F3F3F1")

PW, PH = letter
M = 40                       # page margin
W = PW - 2 * M
FOOT = 64                    # room kept for the footer
CELL_H = 33                  # height of one answer cell
FS = 10                      # smallest text anywhere on the forms
PUBLIC_NOTICE = ("Information you submit becomes a public record and may be released on request under "
                 "Wisconsin's public records law (Wis. Stat. §§ 19.31 to 19.39).")


# ── settings read from the license scripts ───────────────────────────────────
def dog_fees():
    """FEES from dog_licenses.py, read without importing it (it needs network libraries)."""
    src = open(os.path.join(ROOT, "dog_licenses.py"), encoding="utf-8").read()
    for node in ast.parse(src).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "FEES" for t in node.targets):
            return ast.literal_eval(node.value)
    raise SystemExit("FEES not found in dog_licenses.py")


def today():
    d = os.environ.get("PAPER_FORMS_DATE")
    return date.fromisoformat(d) if d else date.today()


def dog_year(d):
    """Dog licenses run January to December. In December the form is for next year
       (the same rule the website uses for its year choice)."""
    return d.year + 1 if d.month == 12 else d.year


def acc_year(d):
    m, day = LICENSE_TYPES["accommodations"]["term"]["next_year_from"]
    return d.year + 1 if (d.month, d.day) >= (m, day) else d.year


def op_years(d):
    """Operator's license years run July 1 to June 30. Returns (start, end) of the current one."""
    start = d.year if d.month >= 7 else d.year - 1
    return start, start + 1


def op_fee(full, month):
    """Same as fee_for in licenses.py: the yearly fee x the months from the month applied in
       through June, / 12, rounded to the cent."""
    months = (6 - month) % 12 + 1
    return round(full * months / 12 + 1e-9, 2)


def money(x):
    return f"${x:,.2f}"


# ── drawing ──────────────────────────────────────────────────────────────────
def register_fonts():
    for name, f in (("Electrolize", "Electrolize-Regular"),):
        if name in pdfmetrics.getRegisteredFontNames():
            continue
        for ext in (".ttf", ".bin"):
            p = os.path.join(ASSETS, f + ext)
            if os.path.exists(p):
                pdfmetrics.registerFont(TTFont(name, p))
                break
        else:
            raise SystemExit(f"font file {f} missing in forms/operator")


class Form:
    """A small layout helper: a cursor that moves down the page, with page breaks."""

    def __init__(self, path, title, short, apply_url, year_label, year_text, total_pages=None,
                 phone=PHONE, email=EMAIL):
        self.c = canvas.Canvas(path, pagesize=letter, invariant=1)
        self.c.setTitle(f"Town of Winchester {title}")
        self.c.setAuthor("Town of Winchester")
        self.c.setSubject(f"{title}, revised {REVISED}")
        self.title, self.short, self.url = title, short, apply_url
        self.phone, self.email = phone, email          # the footer's "Questions:" line
        self.year_label, self.year_text = year_label, year_text
        self.total = total_pages
        self.page = 1
        self.n = 0
        self.y = PH - M
        self.on_back = False

    # fields need unique names in a PDF
    def fname(self, base):
        self.n += 1
        return f"{base}_{self.n}"

    def text_field(self, base, x, y, w, h, tooltip, maxlen=0, comb=False, size=FS + 1, multiline=False):
        flags = []
        if comb:
            flags.append("comb")
        if multiline:
            flags.append("multiline")
        kw = dict(name=self.fname(base), tooltip=tooltip, x=x, y=y, width=w, height=h,
                  borderWidth=0, fillColor=None, textColor=INK, fontName="Helvetica",
                  fontSize=size, fieldFlags=" ".join(flags), forceBorder=False)
        if maxlen:
            kw["maxlen"] = maxlen
        self.c.acroForm.textfield(**kw)

    def checkbox(self, base, x, y, size, tooltip):
        c = self.c
        c.setStrokeColor(INK); c.setLineWidth(1.1); c.setFillColor(white)
        c.roundRect(x, y, size, size, 1.5, stroke=1, fill=1)
        c.acroForm.checkbox(name=self.fname(base), tooltip=tooltip, x=x + 1, y=y + 1, size=size - 2,
                            buttonStyle="check", borderWidth=0, fillColor=white, textColor=INK,
                            forceBorder=False)

    def font(self, name, size, color=INK):
        self.c.setFont(name, size); self.c.setFillColor(color)

    # page handling
    def footer(self):
        c = self.c
        top = M - 6 + 40
        c.setStrokeColor(RULE); c.setLineWidth(0.6); c.line(M, top, PW - M, top)
        if self.url:
            code = qr.QrCodeWidget(self.url, barLevel="M")
            b = code.getBounds(); s = 40
            d = Drawing(s, s, transform=[s / (b[2] - b[0]), 0, 0, s / (b[3] - b[1]), 0, 0]); d.add(code)
            renderPDF.draw(d, c, M, M - 6)
            tx = M + s + 10
            line1 = "Faster online: scan the code or visit " + self.url.replace("https://", "").rstrip("/")
        else:                            # a form with no online version yet: no code
            tx = M
            line1 = f"Questions: {self.phone} or {self.email}"
        self.font("Helvetica-Bold", FS, TEAL)
        mid = (tx + PW - M) / 2          # text centered in the space beside the code
        c.drawCentredString(mid, M + 18, line1)
        self.font("Helvetica", FS, SUB)
        pages = f"Page {self.page} of {self.total}" if self.total else f"Page {self.page}"
        c.drawCentredString(mid, M + 4, f"Town of Winchester · {self.title} · Revised {REVISED} · {pages}")

    def new_page(self, continued_note=True):
        if continued_note and self.y > M + 58:
            self.font("Helvetica-Oblique", FS, SUB)
            self.c.drawRightString(PW - M, M + 44, "Please continue on the back.")
        self.footer()
        self.c.showPage()
        self.page += 1
        self.on_back = True
        self.y = PH - M
        self.font("Electrolize", 12, TEAL)
        self.c.drawString(M, self.y - 10, f"{self.title}, continued")
        self.y -= 22

    def need(self, h):
        if self.y - h < FOOT + 14:
            self.new_page()

    def finish(self):
        self.footer()
        self.c.save()
        return self.page

    # pieces
    def header(self):
        c = self.c
        top = self.y
        logo = ImageReader(os.path.join(ASSETS, "winchester-logo.png"))
        lw, lh = 76, 50
        c.drawImage(logo, M, top - lh, lw, lh, mask="auto")
        self.font("Helvetica-Bold", FS, GOLD)
        c.drawString(M + lw + 12, top - 16, "TOWN OF WINCHESTER · VILAS COUNTY, WISCONSIN")
        room = PW - M - 112 - 12 - (M + lw + 12)
        size = 21
        while size > 14 and pdfmetrics.stringWidth(self.title, "Electrolize", size) > room:
            size -= 0.5
        self.font("Electrolize", size, TEAL)
        c.drawString(M + lw + 12, top - 40, self.title)
        # year box, label centered at its top (Luke)
        bw, bh = 112, 50
        bx = PW - M - bw
        c.setStrokeColor(LINE); c.setLineWidth(0.9); c.setFillColor(white)
        c.rect(bx, top - bh, bw, bh, stroke=1, fill=1)
        self.font("Helvetica-Bold", FS, SUB)
        c.drawCentredString(bx + bw / 2, top - 13, self.year_label)
        size = 18 if len(self.year_text) <= 4 else 15
        self.font("Helvetica-Bold", size, TEAL)
        c.drawCentredString(bx + bw / 2, top - 38, self.year_text)
        self.y = top - bh - 12

    def before_box(self, items, extra=None, send_to="the Town Clerk", phone=PHONE, email=EMAIL):
        c = self.c
        lines = [simpleSplit(t, "Helvetica", FS, W - 44) for t in items]
        foot = [f"Mail or bring it to {send_to}, {OFFICE}.", f"Questions: {phone} or {email}"] + ([extra] if extra else [])
        flines = [simpleSplit(t, "Helvetica", FS, W - 24) for t in foot]
        h = 28 + sum(len(x) for x in lines) * 13 + 2 + sum(len(x) for x in flines) * 13 + 2
        self.need(h)
        top = self.y
        c.setFillColor(TAN); c.setStrokeColor(TANLINE); c.setLineWidth(0.6)
        c.roundRect(M, top - h, W, h, 6, stroke=1, fill=1)
        self.font("Electrolize", 12.5, TEAL)
        c.drawString(M + 12, top - 18, "Before you send this form")
        y = top - 34
        for i, ls in enumerate(lines):
            self.checkbox("before", M + 12, y - 2, 11, items[i])
            self.font("Helvetica", FS)
            for j, ln in enumerate(ls):
                c.drawString(M + 30, y - j * 13, ln)
            y -= 13 * len(ls)
        y -= 3
        for ls in flines:
            for ln in ls:
                self.font("Helvetica", FS, SUB)
                c.drawString(M + 12, y, ln); y -= 13
        self.y = top - h - 10

    def heading(self, num, text, keep=90, intro=None):
        self.need(keep + (14 if intro else 0))
        c = self.c
        self.y -= 6
        c.setStrokeColor(RULE); c.setLineWidth(0.7); c.line(M, self.y, PW - M, self.y)
        self.y -= 17
        self.font("Electrolize", 13.5, TEAL)
        c.drawString(M, self.y, f"{num}. {text}")
        self.y -= 8
        if intro:
            self.font("Helvetica", FS, SUB)
            for ln in simpleSplit(intro, "Helvetica", FS, W):
                self.y -= 12
                c.drawString(M, self.y, ln)
            self.y -= 4

    def label(self, x, y, text, mark, w, hint=None):
        """Bold label with (required) or (optional) after it, then any hint, in gray."""
        c = self.c
        self.font("Helvetica-Bold", FS)
        c.drawString(x, y, text)
        tw = pdfmetrics.stringWidth(text, "Helvetica-Bold", FS)
        for t in ([f" ({mark})"] if mark else []) + ([f"  {hint}"] if hint else []):
            if tw + pdfmetrics.stringWidth(t, "Helvetica", FS) <= w:
                self.font("Helvetica", FS, SUB)
                c.drawString(x + tw, y, t)
                tw += pdfmetrics.stringWidth(t, "Helvetica", FS)

    def row(self, cells, h=CELL_H):
        """cells: dicts with label, w (share of the width), and kind: text (default),
           comb (spec like [2,'/',2,'/',4]), choices (list of option labels), blank, or check."""
        self.need(h)
        c = self.c
        top = self.y
        total = sum(x.get("w", 1) for x in cells)
        x = M
        for cell in cells:
            cw = W * cell.get("w", 1) / total
            c.setStrokeColor(LINE); c.setLineWidth(0.8); c.setFillColor(white)
            c.rect(x, top - h, cw, h, stroke=1, fill=1)
            kind = cell.get("kind", "text")
            mark = cell.get("mark", "required")
            if kind == "note":
                self.font("Helvetica", FS, SUB)
                c.drawString(x + 5, top - 12, cell["label"])
            elif kind != "check":
                self.label(x + 5, top - 12, cell["label"], mark, cw - 10, cell.get("hint"))
            tip = cell["label"]
            if kind == "text":
                self.text_field(cell.get("name", "field"), x + 3, top - h + 2, cw - 6, h - 17, tip,
                                maxlen=cell.get("maxlen", 0))
            elif kind == "comb":
                self.comb(x + 5, top - h + 3, cell["spec"], cell.get("name", "num"), tip)
            elif kind == "choices":
                ox = x + 6
                for opt in cell["options"]:
                    self.checkbox(cell.get("name", "choice"), ox, top - h + 4, 12, f"{tip}: {opt}")
                    self.font("Helvetica", FS + 0.5)
                    c.drawString(ox + 17, top - h + 6, opt)
                    ox += 17 + pdfmetrics.stringWidth(opt, "Helvetica", FS + 0.5) + 18
            elif kind == "check":
                self.checkbox(cell.get("name", "check"), x + 6, top - h / 2 - 6, 12, tip)
                self.font("Helvetica-Bold", FS)
                ls = simpleSplit(cell["label"], "Helvetica-Bold", FS, cw - 32)
                ty = top - h / 2 + (len(ls) - 1) * 6 - 3
                for ln in ls:
                    c.drawString(x + 24, ty, ln); ty -= 12
                if mark:
                    pass
            x += cw
        self.y = top - h

    def comb(self, x, y, spec, base, tip):
        """Guided boxes: numbers are box counts, strings are separators drawn between them."""
        c = self.c
        bw, bh = 13.5, 14
        for part in spec:
            if isinstance(part, str):
                self.font("Helvetica", 12, SUB)
                c.drawCentredString(x + 5, y + 4, part)
                x += 10
                continue
            c.setStrokeColor(LINE); c.setLineWidth(0.8); c.setFillColor(white)
            for i in range(part):
                c.roundRect(x + i * bw, y, bw - 2, bh, 1.5, stroke=1, fill=1)
            self.text_field(base, x, y, part * bw - 2, bh, tip, maxlen=part, comb=True, size=11)
            x += part * bw

    def cards(self, question, options, mark="required", name="choice"):
        """Choice cards side by side, each with a box, a bold choice and one line under it."""
        c = self.c
        n = len(options)
        gap = 8
        cw = (W - gap * (n - 1)) / n
        wrapped = [simpleSplit(d, "Helvetica", FS, cw - 34) for _, d in options]
        h = 22 + 12 * max(len(w) for w in wrapped) + 8
        self.need(h + 18)
        self.label(M, self.y - 12, question, mark, W)
        top = self.y - 18
        for i, (title, _) in enumerate(options):
            x = M + i * (cw + gap)
            c.setStrokeColor(LINE); c.setLineWidth(0.9); c.setFillColor(white)
            c.roundRect(x, top - h, cw, h, 6, stroke=1, fill=1)
            self.checkbox(name, x + 9, top - 20, 13, f"{question}: {title}")
            self.font("Helvetica-Bold", FS + 0.5)
            c.drawString(x + 30, top - 17, title)
            self.font("Helvetica", FS, SUB)
            yy = top - 30
            for ln in wrapped[i]:
                c.drawString(x + 30, yy, ln); yy -= 12
        self.y = top - h - 8

    def simple_choice(self, question, options, mark="required", name="choice", hint=None):
        c = self.c
        self.need(36)
        self.label(M, self.y - 12, question, mark, W)
        if hint:
            self.font("Helvetica", FS, SUB)
            c.drawString(M, self.y - 25, hint)
            self.y -= 13
        ox, oy = M, self.y - 33
        for opt in options:
            self.checkbox(name, ox, oy - 2, 13, f"{question}: {opt}")
            self.font("Helvetica", FS + 0.5)
            c.drawString(ox + 19, oy + 1, opt)
            ox += 19 + pdfmetrics.stringWidth(opt, "Helvetica", FS + 0.5) + 26
        self.y = oy - 10

    def para(self, text, font="Helvetica", size=FS, color=INK, gap=4, indent=0, lead=13):
        c = self.c
        for ln in simpleSplit(text, font, size, W - indent):
            self.need(lead)
            self.font(font, size, color)
            self.y -= lead
            c.drawString(M + indent, self.y, ln)
        self.y -= gap

    def fee_table(self, rows, total_label="Total enclosed", note=None):
        """rows: (description, amount text). Each row has a box to check."""
        c = self.c
        rh = 16
        h = rh * (len(rows) + 2)
        self.need(h + 30)
        top = self.y
        cols = [W - 150, 80, 70]
        heads = ["Fee", "Amount", "Check"]
        c.setLineWidth(0.8); c.setStrokeColor(LINE)
        c.setFillColor(HexColor("#EEF2F2"))
        c.rect(M, top - rh, W, rh, stroke=1, fill=1)
        x = M
        self.font("Helvetica-Bold", FS, SUB)
        for i, hd in enumerate(heads):
            if i == 0:
                c.drawString(x + 5, top - 12, hd)
            else:
                c.drawRightString(x + cols[i] - 6, top - 12, hd)
            x += cols[i]
        y = top - rh
        for desc, amt in rows:
            c.setFillColor(white); c.rect(M, y - rh, W, rh, stroke=1, fill=1)
            self.font("Helvetica", FS)
            c.drawString(M + 5, y - 12, desc)
            c.drawRightString(M + cols[0] + cols[1] - 6, y - 12, amt)
            self.checkbox("fee", M + W - 22, y - 14, 12, desc)
            y -= rh
        c.setFillColor(white); c.rect(M, y - rh, W, rh, stroke=1, fill=1)
        self.font("Helvetica-Bold", FS)
        c.drawString(M + 5, y - 12, total_label)
        c.drawString(M + cols[0] + 6, y - 12, "$")
        self.text_field("total", M + cols[0] + 14, y - rh + 2, cols[1] + cols[2] - 20, rh - 4, total_label)
        for xx in (M + cols[0], M + cols[0] + cols[1]):
            c.line(xx, top, xx, y if xx == M + cols[0] + cols[1] else y - rh)
        self.y = y - rh - 6
        if note:
            self.para(note, color=SUB)

    def month_grid(self, items, cols=3):
        """Months and their fees in a grid, each with a box to check, then the total."""
        c = self.c
        rh = 18
        rows = (len(items) + cols - 1) // cols
        self.need(rh * (rows + 1) + 8)
        top = self.y
        cw = W / cols
        c.setLineWidth(0.8); c.setStrokeColor(LINE)
        for i, (m, amt) in enumerate(items):
            col, r = i // rows, i % rows
            x, y = M + col * cw, top - (r + 1) * rh
            c.setFillColor(white); c.rect(x, y, cw, rh, stroke=1, fill=1)
            self.checkbox("month", x + 6, y + 3, 12, f"Applying in {m}")
            self.font("Helvetica", FS)
            c.drawString(x + 24, y + 5, m)
            c.drawRightString(x + cw - 8, y + 5, amt)
        y = top - (rows + 1) * rh
        c.setFillColor(white); c.rect(M, y, W, rh, stroke=1, fill=1)
        self.font("Helvetica-Bold", FS)
        c.drawString(M + 6, y + 5, "Total enclosed  $")
        self.text_field("total", M + 96, y + 2, 120, rh - 4, "Total enclosed")
        self.y = y - 6

    def notes_box(self, label="Anything the Clerk should know", h=36):
        self.row([{"label": label, "mark": "optional", "name": "notes"}], h=h)

    def payment(self, hint=None, online=True):
        # online=False: no "Pay online" choice (Short Term Rental: mail or drop off only, Luke Dec 31, 2026)
        self.simple_choice("How will you pay?", (["Pay online"] if online else []) + ["Mail cash or check", "Drop off cash or check"],
                           name="pay", hint=hint)

    def signature(self, statement, notice=PUBLIC_NOTICE):
        self.need(128)
        self.para(statement, gap=6)
        self.row([{"label": "Signature", "kind": "blank", "w": 2.1},
                  {"label": "Date", "kind": "comb", "spec": [2, "/", 2, "/", 4], "w": 1, "name": "date"}], h=40)
        c = self.c
        # the X and line to sign on
        self.font("Helvetica-Bold", 13, INK)
        c.drawString(M + 6, self.y + 8, "X")
        c.setStrokeColor(INK); c.setLineWidth(0.8)
        c.line(M + 20, self.y + 7, M + W * 2.1 / 3.1 - 10, self.y + 7)
        self.row([{"label": "Printed name", "name": "printed_name"}])
        self.y -= 4
        self.para(notice, color=SUB, gap=2)

    def office_box(self, entered="Entered in Hub"):
        h = 44
        self.need(h + 10)
        c = self.c
        self.y -= 8
        top = self.y
        c.setFillColor(OFFBG); c.setStrokeColor(LINE); c.setLineWidth(1)
        c.setDash(4, 3)
        c.roundRect(M, top - h, W, h, 6, stroke=1, fill=1)
        c.setDash()
        self.font("Helvetica-Bold", FS, TEAL)
        c.drawString(M + 12, top - 16, "Office use only, please don't write here")
        self.font("Helvetica", FS)
        c.drawString(M + 12, top - 34, entered)
        c.setStrokeColor(INK); c.setLineWidth(0.7)
        c.line(max(M + 88, M + 18 + pdfmetrics.stringWidth(entered, "Helvetica", FS)), top - 35, M + 260, top - 35)
        c.drawString(M + 290, top - 34, "Initials")
        c.line(M + 330, top - 35, M + 420, top - 35)
        self.y = top - h

    def tax_lines(self, rows):
        """A tax worksheet: rows of (line number, label, hint, total?). Each line has a $ box.
           Total lines get the tan fee fill so they stand out."""
        c = self.c
        nw, aw = 34, 130                     # line number and amount columns
        dw = W - nw - aw
        heights = []
        for _, lab, hint, _ in rows:
            n = len(simpleSplit(hint, "Helvetica", FS, dw - 12)) if hint else 0
            heights.append(max(26, 16 + 12 * n))
        self.need(16 + sum(heights))          # keep the lines together on one page
        top = self.y
        c.setLineWidth(0.8); c.setStrokeColor(LINE)
        c.setFillColor(HexColor("#EEF2F2")); c.rect(M, top - 16, W, 16, stroke=1, fill=1)
        self.font("Helvetica-Bold", FS, SUB)
        c.drawString(M + 6, top - 12, "Line")
        c.drawString(M + nw + 6, top - 12, "What to enter (instructions are on the back)")
        c.drawRightString(M + W - 6, top - 12, "Amount")
        y = top - 16
        for (num, lab, hint, total), h in zip(rows, heights):
            if y - h < FOOT + 14:
                self.y = y
                self.new_page()
                y = self.y
            c.setStrokeColor(LINE); c.setLineWidth(0.8)
            c.setFillColor(TAN if total else white)
            c.rect(M, y - h, W, h, stroke=1, fill=1)
            c.line(M + nw, y, M + nw, y - h); c.line(M + nw + dw, y, M + nw + dw, y - h)
            self.font("Helvetica-Bold", FS + 1, TEAL)
            c.drawCentredString(M + nw / 2, y - 15, str(num))
            self.font("Helvetica-Bold", FS)
            c.drawString(M + nw + 6, y - 13, lab)
            if hint:
                self.font("Helvetica", FS, SUB)
                yy = y - 25
                for ln in simpleSplit(hint, "Helvetica", FS, dw - 12):
                    c.drawString(M + nw + 6, yy, ln); yy -= 12
            ax = M + nw + dw
            self.font("Helvetica-Bold", FS + 1)
            c.drawString(ax + 8, y - h / 2 - 4, "$")
            c.setStrokeColor(INK); c.setLineWidth(0.6)
            c.line(ax + 18, y - h / 2 - 6, ax + aw - 8, y - h / 2 - 6)
            self.text_field(f"line{num}", ax + 18, y - h / 2 - 5, aw - 26, 16, f"Line {num}: {lab}")
            y -= h
        self.y = y - 6

    def back_page(self, new=False):
        """Move to the back for reference text, unless the questions already did."""
        if new or not self.on_back:
            self.new_page(continued_note=True)
        else:
            self.y -= 8


# ── the three forms ──────────────────────────────────────────────────────────
OPT = "optional"


def build_dog(path, d, total=None):
    fees = dog_fees()
    year = dog_year(d)
    f = Form(path, "Dog License Application", "dog", "https://winchesterwi.com/dog-license-calculator",
             "License year", str(year), total)
    f.header()
    f.before_box(["Part 3 is filled in from your dog's rabies certificate. Attaching a copy is optional.",
                  "Payment is enclosed, or you'll pay online or drop it off (see part 5).",
                  "The form is signed and dated. Use one application per dog."])
    f.heading(1, "Owner", keep=4 * CELL_H)
    f.row([{"label": "First name", "name": "owner_first"}, {"label": "Last name", "name": "owner_last"}])
    f.row([{"label": "Mailing address", "w": 1.6, "name": "address"},
           {"label": "Address line 2", "mark": OPT, "w": 1, "name": "address2"}])
    f.row([{"label": "City", "w": 1.3, "name": "city"}, {"label": "State", "w": 0.75, "name": "state", "maxlen": 2},
           {"label": "ZIP", "kind": "comb", "spec": [5], "w": 0.8, "name": "zip"},
           {"label": "Phone", "kind": "comb", "spec": [3, "-", 3, "-", 4], "w": 1.4, "name": "phone"}])
    f.row([{"label": "Email", "name": "email", "hint": "Your license certificate is emailed here."}])
    f.heading(2, "Dog", keep=3 * CELL_H)
    f.row([{"label": "Dog's name", "name": "dog_name"},
           {"label": "Breed", "name": "breed", "hint": 'Not sure? Write "Mixed".'}])
    f.row([{"label": "Color", "name": "color"}, {"label": "Microchip number", "mark": OPT, "name": "microchip"}])
    f.row([{"label": "Sex", "kind": "choices", "options": ["Male", "Female"], "name": "sex"},
           {"label": "Spayed or neutered?", "kind": "choices", "options": ["Yes", "No"], "name": "fixed"}])
    f.heading(3, "Rabies vaccination", keep=3 * CELL_H,
              intro="Copy these from your dog's rabies certificate. The vaccination must be current.")
    f.row([{"label": "Veterinarian or clinic", "w": 1.75, "name": "vet"},
           {"label": "Vaccination expires", "kind": "comb", "spec": [2, "/", 2, "/", 4], "w": 1.25, "name": "rabies_exp"}])
    f.row([{"label": "Vaccine manufacturer", "name": "manufacturer"},
           {"label": "Serial or lot number", "mark": OPT, "name": "serial"}])
    f.row([{"label": "A copy of the rabies certificate is attached (optional).",
            "kind": "check", "name": "rabies_copy"}], h=26)
    f.heading(4, "License and tag", keep=150)
    f.cards("Are you replacing a lost tag?", [
        ("No", "This is a new application or renewal for a dog."),
        ("Yes", "You were already granted a license for a dog the current year and need a replacement tag.")],
        name="lost_tag")
    f.cards("How would you like to get your tag?", [
        ("Mail it to me", "We mail the tag to your mailing address, free."),
        ("I'll pick it up", f"Pick up your tag at the Town Clerk's office, {OFFICE.split(',')[0]}.")],
        name="tag_delivery")
    f.heading(5, "Fee and payment", keep=150)
    f.fee_table([
        ("Spayed or neutered dog", money(fees["fixed"])),
        ("Dog not spayed or neutered", money(fees["intact"])),
        ("Late fee: received after March 31, or after the dog turns 5 months old", "add " + money(fees["late"])),
    ])
    f.payment(hint=f"Make checks payable to {PAYEE}.")
    f.notes_box()
    f.heading(6, "Signature", keep=130)
    # Luke, Dec 21, 2026: the rabies certificate copy is optional; the owner certifies the vaccination
    f.signature("I certify under penalty of perjury that this dog is currently vaccinated against rabies, "
                "and that the information on this application is true and correct.")
    f.office_box()
    return f.finish()


def build_operator(path, d, total=None):
    cfg = LICENSE_TYPES["operator"]
    full = float(cfg["fee"])
    s, e = op_years(d)
    now = f"{s}-{str(e)[2:]}"
    f = Form(path, "Operator's License Application", "operator", cfg["apply_url"], "License year", now, total)
    f.header()
    f.before_box(["New applications: a copy of your Responsible Beverage Server Training certificate is attached.",
                  "Payment is enclosed, or you'll pay online or drop it off (see part 5).",
                  "The form is signed and dated."])
    f.heading(1, "Application type", keep=110)
    f.cards("Is this a new application or a renewal?", [
        ("New application", "You don't have an active Town of Winchester operator's license. You'll attach "
                            "your training certificate."),
        ("Renewal", f"You have an active Town of Winchester operator's license. Your new license covers the "
                    f"next license year at the full {money(full)} fee. Your training certificate is optional.")],
        name="kind")
    f.row([{"label": f"Renewals: your {now} license number", "mark": None, "w": 2, "name": "current_number"}])
    f.heading(2, "Applicant", keep=3 * CELL_H)
    f.row([{"label": "Full name", "w": 1.75, "name": "name"},
           {"label": "Date of birth", "kind": "comb", "spec": [2, "/", 2, "/", 4], "w": 1.25, "name": "dob"}])
    f.row([{"label": "Residing at", "name": "residence", "hint": "Street address, city, state and ZIP"}])
    f.row([{"label": "Phone", "kind": "comb", "spec": [3, "-", 3, "-", 4], "w": 1.25, "name": "phone"},
           {"label": "Email", "w": 1.75, "name": "email"}])
    f.row([{"label": "Social Security number", "kind": "comb", "spec": [3, "-", 2, "-", 4], "w": 1.25, "name": "ssn"},
           {"label": "Used only for the background check.", "kind": "note", "w": 1.75}])
    f.heading(3, "Where you'll serve", keep=2 * CELL_H)
    f.row([{"label": "Business where you'll serve", "name": "employment"},
           {"label": "Business street address", "name": "premises_street"}])
    f.row([{"label": "I don't work with a specific business. Check this if you don't serve at a particular bar, "
                     "restaurant or store. Your license will say \u201cNot specified\u201d.", "kind": "check",
            "name": "no_business"}], h=30)
    f.heading(4, "Proof of training", keep=40)
    f.row([{"label": "A copy of my Responsible Beverage Server Training certificate is attached "
                     "(required for new applications, optional for renewals).", "kind": "check", "name": "training"}], h=30)
    f.heading(5, "Fee and payment", keep=190,
              intro=f"The {money(full)} yearly fee is prorated by month to June 30. Check the month you apply in. "
                    f"Renewing? Check July: your new license is for the next year at the full fee.")
    months = ["July", "August", "September", "October", "November", "December",
              "January", "February", "March", "April", "May", "June"]
    order = [7, 8, 9, 10, 11, 12, 1, 2, 3, 4, 5, 6]
    f.month_grid([(m, money(op_fee(full, n))) for m, n in zip(months, order)])
    f.payment(hint=f"Paying online works for the full {money(full)} fee only. Make checks payable to {PAYEE}.")
    f.notes_box("Notes for the Clerk")
    f.heading(6, "Certification and signature", keep=130)
    f.signature("I certify that I am a person over 18 years of age and that I have successfully completed a "
                "Responsible Beverage Server Training Course.")
    f.back_page()
    f.heading(7, "Good to know", keep=60)
    for t in ["Operator's licenses run July 1 to June 30 and are issued under Wis. Stat. § 125.17.",
              "Once the office has your application and payment, the Clerk runs a background check and contacts "
              "you when your license is ready to pick up or is mailed."]:
        f.para(t, gap=2)
    f.office_box()
    return f.finish()


ACC_DEFS = [
    ("Application for a Short Term Rental License",
     "Every person or organization furnishing rooms or lodging or owning or operating a hotel or a motel or "
     "short-term rental in the Town of Winchester shall file an application for a Short Term Rental "
     "License for each place of business. Every application for a Short Term Rental License "
     "shall be made upon this form prescribed and provided by the Town."),
    ("1. Wisconsin Seller's Permit",
     "A seller's permit is required for every individual, partnership, corporation, or other organization with "
     "a Wisconsin sales location making retail sales, including leases, licenses, or rentals, of taxable "
     "products in Wisconsin, unless all sales are exempt from sales or use tax. Additional information can be "
     "found at https://www.revenue.wi.gov/Pages/FAQS/pcs-seller.aspx"),
    ("2. Vilas County Tourist Rooming House Permit",
     "The operation of a Tourist Rooming House (TRH) in most of Vilas County requires an annual permit from the "
     "Zoning & Planning Department. Tourist rooming houses, often called short term rentals, generally consist "
     "of single-family dwellings, cabins, or apartments which are rented for a term of less than 30 days and "
     "are often listed online with such services as AirBNB, VRBO, or Vacasa. Additional information can be "
     "found at https://www.vilascountywi.gov/departments/administration___officials/zoning_and_planning/"
     "tourist_rooming_.php"),
    ("3. Vilas County Tourist Rooming House License from the Health Department",
     "The Department of Public Health requirements for safe operation can be found at "
     "https://www.vilascountywi.gov/departments/services/public_health_department/environmentalhealthapps.php"),
    ("4. Marketplace",
     "A person that provides a platform through which a lodging operator, or the authorized agent of the "
     "lodging operator, offers a short-term rental or vacation rental to an occupant. Examples of such services "
     "are AirBNB, VRBO, or Vacasa. It is the owner's responsibility to pay any taxes due in event of "
     "marketplace inaccuracy and advised to review Wisconsin State Statute 66.0615(2) regarding tax payment "
     "obligations."),
    ("5. Resident agent",
     "A resident agent is required for all tourist rooming houses. The owner may be the resident agent if they "
     "meet all requirements of this section. (a) The resident agent must be an adult person residing within "
     "Vilas County or within a forty (40) mile radius of the subject tourist rooming house or a corporate entity "
     "with physical offices located within Vilas County or within a forty (40) mile radius of the subject "
     "tourist rooming house. (b) The resident agent must be authorized by the owner to act as the agent for the "
     "owner for the following purposes: (i) Receipt of service of notice of violation of the provisions of this "
     "Ordinance; (ii) Service of process pursuant to this Ordinance; and (iii) Granting permission for Vilas "
     "County or its agents to enter the property permitted under this Article for the purpose of inspection and "
     "enforcement of all Ordinances for which the Department is responsible."),
]


def build_accommodations(path, d, total=None):
    cfg = LICENSE_TYPES["accommodations"]
    fee = float(cfg["fee"])
    contact = cfg.get("contact") or {}   # the Town Treasurer for Short Term Rentals (Luke, Dec 31, 2026)
    f = Form(path, cfg["name"], "accommodations", cfg["apply_url"],
             "License year", str(acc_year(d)), total)
    f.header()
    f.before_box(["Copies of your Wisconsin Seller Permit, Vilas County Tourist Rooming House Permit and "
                  "Tourist Rooming House License (or their applications) are attached.",
                  "Payment is enclosed, or you'll drop it off (see part 5).",
                  "The form is signed and dated. Use one application for each place of business."],
                 extra="Definitions for the numbered items are on the back.",
                 send_to=contact.get("title", "the Town Clerk"), phone=contact.get("phone", PHONE), email=contact.get("email", EMAIL))
    f.heading(1, "License", keep=90)
    f.cards("Is this a new license or a renewal?", [
        ("New", "This property hasn't had a Town of Winchester Short Term Rental license before."),
        ("Renewal", "This property had a Town of Winchester Short Term Rental license last year.")], name="kind")
    f.heading(2, "Property and owner", keep=4 * CELL_H)
    f.row([{"label": "Name of property to be rented", "name": "property_name"},
           {"label": "Physical address of rental property", "name": "property_address"}])
    f.row([{"label": "Name of owner", "name": "owner_name"},
           {"label": "Mailing address of owner", "name": "owner_mailing"}])
    f.row([{"label": "Phone number of owner", "kind": "comb", "spec": [3, "-", 3, "-", 4], "w": 1.25, "name": "owner_phone"},
           {"label": "Email address of owner", "w": 1.75, "name": "owner_email"}])
    f.row([{"label": "Legal organization", "kind": "choices", "name": "legal_org",
            "options": ["Sole proprietorship", "Partnership", "Corporation", "LLC"]}])
    f.heading(3, "Permits and licenses", keep=4 * CELL_H, intro="Attach a copy of each permit or license, or of its application.")
    for lab, nm, ref in [("Wisconsin Seller Permit number", "seller_permit", "1"),
                         ("Vilas County Tourist Rooming House Permit number, from Planning and Zoning", "trh_permit", "2"),
                         ("Vilas County Tourist Rooming House License number, from the Health Department", "trh_license", "3")]:
        f.row([{"label": lab, "mark": None, "w": 2.6, "name": nm, "hint": f"(see {ref} on the back)"},
               {"label": "Copy attached", "kind": "check", "w": 0.8, "name": nm + "_copy"}])
    f.row([{"label": "Do you use a marketplace? (see 4)", "kind": "choices", "options": ["Yes", "No", "Sometimes"],
            "w": 1.3, "name": "marketplace"},
           {"label": "If so, which companies", "mark": None, "w": 1.7, "name": "marketplaces"}])
    f.heading(4, "Resident agent", keep=3 * CELL_H, intro="See 5 on the back for who can be the resident agent.")
    f.row([{"label": "The owner is the resident agent. You can leave the agent's details blank.", "kind": "check",
            "name": "owner_is_agent"}], h=26)
    f.row([{"label": "Name of agent", "name": "agent_name"}, {"label": "Address of agent", "name": "agent_address"}])
    f.row([{"label": "Phone number of agent", "kind": "comb", "spec": [3, "-", 3, "-", 4], "w": 1.25, "name": "agent_phone"},
           {"label": "Email address of agent", "mark": OPT, "w": 1.75, "name": "agent_email"}])
    f.heading(5, "Fee and payment", keep=110)
    f.fee_table([(f"{cfg['name']}, {acc_year(d)} (each place of business)", money(fee))])
    f.payment(hint=f"Mail or drop off cash or a check. Make checks payable to {PAYEE}.", online=False)
    f.notes_box("Notes for the Clerk")
    f.heading(6, "Certification and signature", keep=130)
    f.signature("I hereby certify that the answers to the above questions are true and correct to the best of my "
                "knowledge and have read the information included in the instructions and will comply as required.")
    f.office_box()
    f.back_page(new=True)
    f.heading(7, "Definitions", keep=60)
    for t, body in ACC_DEFS:
        f.para(t, font="Helvetica-Bold", gap=0)
        f.para(body, gap=5)
    f.heading(8, "Instructions", keep=60)
    for t in [f"The cost for this Short Term Rental License is {money(fee)} and should be returned with the form.",
              "The purpose of this Short Term Rental License is to prepare the Town and the Owner for the "
              "collection and reporting of the Short Term Rental tax.",
              "Please complete this form and mail to the address listed on the form.",
              "The Clerk and Treasurer will review the form for completeness, assign a license number and "
              "return a copy of the form to the owner.",
              "Additional information and forms can be found on the town website."]:
        f.para(t, gap=2)
    return f.finish()


# Short Term Rental Tax Quarterly Return (the Accommodations Tax Quarterly Return until Dec 31, 2026, when Luke
# renamed accommodations tax and room tax to Short Term Rental everywhere, the ordinance's title included, and made
# the Town Treasurer the contact: LICENSE_TYPES["accommodations"]["contact"]). Sources:
#  - Ordinance 2026-08, Short Term Rental Tax (effective Dec 9, 2026), Section VI: 4.5% of gross
#    receipts, due by April 30, July 31, October 31 and January 31, paid to the Town of Winchester
#    and sent to the Town Treasurer, $50.00 late fee plus 1% a month interest on the unpaid
#    balance, returns kept confidential (VI.L), Gross Receipts defined in Section IV.C.
#  - The Town's return, revision Oct 31, 2026: the same seven lines, the business details asked,
#    the line instructions, "A return must be filed even if no tax is due" and check or money order.
QR_TAX_RATE = 0.045
QR_LATE_FEE = 50.00
QUARTERS = [("1st quarter", "Due by April 30"),
            ("2nd quarter", "Due by July 31"),
            ("3rd quarter", "Due by October 31"),
            ("4th quarter", "Due by January 31")]
CONFIDENTIAL = ("Tax returns are confidential. Under Section VI.L of Ordinance 2026-08, the Town Treasurer "
                "may share them only with the owner or lodging marketplace that filed the return or their "
                "legal representatives, the Wisconsin Department of Revenue, or as the law or a court order "
                "requires.")


def quarterly_year(d):
    """The tax year printed in the corner box. In January the return due is the 4th quarter of the
       year before (due January 31), so January shows last year; February on shows this year.
       The workflow rebuilds on the 1st of each month, so the box changes by itself."""
    return d.year - 1 if d.month == 1 else d.year


def build_quarterly(path, d, total=None):
    pct = f"{QR_TAX_RATE * 100:g}%"
    contact = LICENSE_TYPES["accommodations"].get("contact") or {}
    phone, email = contact.get("phone", PHONE), contact.get("email", EMAIL)
    f = Form(path, "Short Term Rental Tax Quarterly Return", "quarterly return", None, "Tax year",
             str(quarterly_year(d)), total, phone=phone, email=email)
    f.header()
    f.before_box(["Every line is filled in. A return must be filed each quarter, even if no tax is due.",
                  "A check or money order for line 7 is enclosed, payable to the Town of Winchester.",
                  "The return is signed and dated. Use one return for each Town license number."],
                 send_to="the Town Treasurer", phone=phone, email=email)
    f.heading(1, "Quarter", keep=80)
    f.cards("Which calendar quarter is this return for?", QUARTERS, name="quarter")
    f.heading(2, "Business", keep=3 * CELL_H)
    f.row([{"label": "Business name", "w": 1.75, "name": "business_name"},
           {"label": "Town license number", "w": 1.25, "name": "license_number"}])
    f.row([{"label": "Business address", "name": "business_address"}])
    f.row([{"label": "Owner or resident manager", "w": 1.75, "name": "owner"},
           {"label": "Phone", "kind": "comb", "spec": [3, "-", 3, "-", 4], "w": 1.25, "name": "phone"}])
    f.heading(3, "Tax due", keep=200)
    f.tax_lines([
        (1, "Gross room receipts", "Everything charged for rooms or lodging this quarter, not counting taxes.", False),
        (2, "Exempt sales", "Sales that aren't taxed. Subtract these.", False),
        (3, "Receipts where a marketplace paid the tax",
         "Sales where a marketplace like Airbnb or VRBO paid the tax for you.", False),
        (4, "Taxable room receipts", "Line 1 minus line 2 and line 3.", False),
        (5, "Gross tax", f"{pct} of line 4 (multiply line 4 by {QR_TAX_RATE:g}).", False),
        (6, "Late fee and interest", f"Only if late: {money(QR_LATE_FEE)} plus 1% a month interest on the "
                                     f"unpaid balance.", False),
        (7, "Total tax due", "Line 5 plus line 6. This is the amount you pay.", True),
    ])
    f.row([{"label": "Marketplace documentation is attached (required if you use line 3).", "kind": "check",
            "name": "marketplace_docs"}], h=26)
    f.heading(4, "Signature", keep=130)
    f.signature("I certify that the information on this return is true and correct.", notice=CONFIDENTIAL)
    f.office_box("Date received")
    f.back_page()
    f.heading(5, "Instructions", keep=60)
    for t, body in [
        ("Line 1. Gross room receipts.",
         "Enter the entire sales price charged to the purchaser, excluding applicable taxes, including all "
         "charges applicable to facilitating the sale such as, but not limited to, cleaning costs, fees, and "
         "the cost of consumable supplies provided at an extra charge, insofar as applicable to receipts from "
         "furnishing rooms or lodging to transients by hotel keepers, motel operators and other owners or "
         "lodging marketplaces furnishing lodging available to the public (Ordinance 2026-08, Section IV.C)."),
        ("Line 2. Exempt sales.",
         "Enter the total of sales exempt from tax. This includes nontaxable sales and sales for which you "
         "received an exemption certificate, Certificate of Exempt Status number, or other documentation as "
         "outlined in the appendix of Wisconsin Department of Revenue Publication 219."),
        ("Line 3. Receipts where the tax was paid by a marketplace.",
         "Enter the total sales made through third-party lodging marketplaces that paid the tax to the Town of "
         "Winchester for you. Attach documentation showing both the revenue and the tax paid to the Town. You "
         "can only use this line with that documentation."),
        ("Line 6. Late fee and interest.",
         f"If the return or payment is late, enter the {money(QR_LATE_FEE)} late fee plus interest of 1% a "
         "month on the unpaid balance. Interest keeps adding up until the balance is paid."),
    ]:
        f.para(t, font="Helvetica-Bold", gap=0)
        f.para(body, gap=5)
    f.para("Late payments or returns, and returns without the required information, can also lead to "
           "cancellation of your Short Term Rental license (Ordinance 2026-08, Section VI.B).", gap=2)
    return f.finish()


# Driveway permit fee, from the Town Fee Schedule (Ordinance 2026-05 sets fees by the Fee Schedule).
# The online form at winchesterwi.com/permits states the same $100.
DRIVEWAY_FEE = 100


def build_driveway(path, d, total=None):
    """Asks exactly what the Driveway tab of the online form at winchesterwi.com/permits asks,
       with the same labels, in the same order. The map pin becomes a box to sketch or describe
       where the driveway meets the road. Board decisions (culvert required, conditions, dates)
       are kept in the Driveway register, so the form has no Town official section."""
    fee = money(DRIVEWAY_FEE).replace(".00", "")
    f = Form(path, "Driveway Permit Application", "driveway", "https://winchesterwi.com/permits",
             "Permit fee", fee, total)
    f.header()
    f.before_box([f"The {fee} non-refundable fee is enclosed, or you'll pay online at winchesterwi.com/permits. "
                  f"Make checks payable to {PAYEE}.",
                  "All five statements in part 5 are checked, and the form is signed and dated."],
                 extra="Applications must be received before the Board meeting where they'll be considered. "
                       "Driveways on County Highways W, J, K and O need a Vilas County permit instead.")
    f.heading(1, "Applicant information", keep=4 * CELL_H)
    f.row([{"label": "Full name", "name": "name"}])
    f.row([{"label": "Mailing address", "name": "address"}])
    f.row([{"label": "City", "w": 1.4, "name": "city"}, {"label": "State", "w": 0.6, "name": "state", "maxlen": 2},
           {"label": "ZIP", "kind": "comb", "spec": [5], "w": 0.8, "name": "zip"}])
    f.row([{"label": "Phone", "kind": "comb", "spec": [3, "-", 3, "-", 4], "w": 1.25, "name": "phone"},
           {"label": "Email", "w": 1.75, "name": "email"}])
    f.heading(2, "Location information", keep=3 * CELL_H)
    f.row([{"label": "Address or Parcel ID of property", "name": "parcel",
            "hint": "Vilas County parcel IDs look like 28-XXXX"}])
    f.row([{"label": "Road the driveway will access", "name": "road", "hint": "Town road name"}])
    f.row([{"label": "Driveway will provide access to", "name": "access_to", "hint": "Home, cabin, garage, etc."},
           {"label": "Current zoning of property", "mark": OPT, "name": "zoning",
            "hint": "Residential, etc."}])
    f.heading(3, "Description of proposed work", keep=4 * CELL_H)
    f.row([{"label": "Surface material", "name": "surface", "hint": "Gravel, paved, etc."},
           {"label": "Driveway width at property line", "name": "width", "hint": "In feet"}])
    f.simple_choice("Does a drainage structure (culvert) currently exist?", ["Yes", "No"], name="culvert_exists")
    f.row([{"label": "Culvert diameter", "mark": "if yes", "name": "culvert_diameter"},
           {"label": "Culvert length", "mark": "if yes", "name": "culvert_length"},
           {"label": "Culvert material", "mark": "if yes", "name": "culvert_material",
            "hint": "Steel, plastic, etc."}])
    f.row([{"label": "Contractor performing work", "mark": OPT, "w": 1.75, "name": "contractor"},
           {"label": "Contractor phone", "mark": OPT, "kind": "comb", "spec": [3, "-", 3, "-", 4], "w": 1.25,
            "name": "contractor_phone"}])
    f.heading(4, "Driveway location", keep=150,
              intro="Mark where the driveway meets the road. Sketch it below, or describe it, "
                    "such as the distance and direction from the nearest address or crossroad.")
    f.row([{"label": "Where the driveway meets the road", "name": "location"}], h=120)
    f.heading(5, "Certification", keep=5 * 24 + 20, intro="Check each statement (required).")
    for i, t in enumerate(["I certify the information provided is accurate and complete.",
                           "I understand work may not begin until the permit is approved by the Town Board.",
                           "I understand the driveway should be staked out prior to inspection.",
                           f"I understand a non-refundable {fee} fee is required with this application.",
                           "I understand the Town reserves the right to final inspection after completion."], 1):
        f.row([{"label": t, "kind": "check", "name": f"dw_ack{i}"}], h=24)
    f.heading(6, "Signature", keep=130)
    f.signature("Sign and date after checking the statements in part 5.")
    f.office_box("Entered in Driveway register")
    return f.finish()


RECORDS_URL = "https://records.winchesterwi.com"   # the portal's "Submit a records request" button opens the online form


def build_records_request(path, d, total=None):
    """The paper version of the online public records request form (Luke, Dec 24, 2026): the same
       questions, nothing required in part 1, and an office-use box for the request number. No
       signature: requesters don't have to identify themselves (Wis. Stat. 19.35(1)(i))."""
    f = Form(path, "Public Records Request", "records", RECORDS_URL, "Request number", "", total)
    f.header()
    f.before_box(["Part 2 describes the records as specifically as you can, with a time period.",
                  "Part 1 is optional. Without a way to reach you, we can't tell you when your records are ready.",
                  "No payment is due with this form. If copies cost anything, you'll be told the amount first."],
                 extra="You can also request records by email, by phone or in person. This form is encouraged, not required.")
    f.heading(1, "Contact information (optional)", keep=4 * CELL_H,
              intro="You don't have to give your name or contact information to request public records "
                    "(Wis. Stat. \u00a7 19.35(1)(i)). It lets us tell you if your request needs more time, "
                    "involves a fee, or is ready.")
    f.row([{"label": "Name", "mark": OPT, "name": "contact_name", "hint": 'Left blank, you\'re "Requestor".'}])
    f.row([{"label": "How should we contact you?", "kind": "choices", "mark": OPT, "name": "contact_method",
            "options": ["Email", "Phone", "Mail"]}])
    f.row([{"label": "Email", "mark": OPT, "w": 1.7, "name": "email"},
           {"label": "Phone", "mark": OPT, "kind": "comb", "spec": [3, "-", 3, "-", 4], "w": 1.3, "name": "phone"}])
    f.row([{"label": "Mailing address", "mark": OPT, "name": "mailing_address", "hint": "Street, city, state and ZIP"}])
    f.heading(2, "Records requested", keep=5 * CELL_H,
              intro="Describe the records as specifically as possible. A request without a reasonable limit on its "
                    "subject or time period may be denied (Wis. Stat. \u00a7 19.35(1)(h)). Check all that apply.")
    f.row([{"label": "Meeting minutes", "kind": "check", "name": "t_minutes"},
           {"label": "Financial reports", "kind": "check", "name": "t_financial"},
           {"label": "Permits and licenses", "kind": "check", "name": "t_permits"}], h=26)
    f.row([{"label": "Tax roll and assessments", "kind": "check", "name": "t_tax"},
           {"label": "Election records", "kind": "check", "name": "t_elections"},
           {"label": "Other (describe below)", "kind": "check", "name": "t_other"}], h=26)
    f.row([{"label": "Date range: from", "kind": "comb", "spec": [2, "/", 2, "/", 4], "w": 1.05, "name": "date_start", "mark": None},
           {"label": "to", "kind": "comb", "spec": [2, "/", 2, "/", 4], "w": 1.05, "name": "date_end", "mark": None},
           {"label": "Not date-specific (describe below)", "kind": "check", "w": 0.9, "name": "not_dated"}])
    f.row([{"label": "Additional info pertaining to this request", "mark": OPT, "name": "additional_info",
            "hint": "Which meeting, report, parcel or permit, and anything else that helps"}], h=96)
    f.heading(3, "Departments (optional)", keep=60, intro="Check any department the records may come from, if you know.")
    f.row([{"label": x, "kind": "check", "name": "dept"} for x in ("Clerk", "Treasurer", "Supervisor", "Chairman", "Fire")], h=24)
    f.row([{"label": x, "kind": "check", "name": "dept"} for x in ("Planning and Zoning", "Town Crew", "EMS", "Other", "Not sure")], h=24)
    f.heading(4, "How you'd like the records", keep=80, intro="Check one or more.")
    f.row([{"label": "Digital (PDF), emailed", "kind": "check", "name": "d_email"},
           {"label": "Printed copy, mailed (printing and postage fees may apply)", "kind": "check", "name": "d_mail"}], h=30)
    f.row([{"label": "Printed copy, pickup (printing fees may apply)", "kind": "check", "name": "d_pickup"},
           {"label": "View in person at Town Hall", "kind": "check", "name": "d_view"}], h=30)
    f.heading(5, "Fees", keep=80)
    f.para("Black and white copies are $0.25 a page and color copies $0.50 a page. Electronic copies are free where "
           "practicable. Certified copies are $1.00 a page plus the copy fee. Staff time over 30 minutes to locate, "
           "compile or redact records is $15.00 an hour. Postage and other media cost what they cost the Town "
           "(Ordinance 2026-03). There is no fee to examine records without copies.", gap=4)
    f.row([{"label": "I understand that fees may apply for copies, and that I will be notified of any amounts before anything is charged.",
            "kind": "check", "name": "fee_ack"}], h=28)
    f.office_box("Entered in Hub as RR-")
    f.back_page()
    f.heading(6, "Good to know", keep=60)
    for t in ["Requests are typically filled within 3 to 5 business days. If yours needs more time, you'll be told "
              "and given a date, if you left a way to reach you.",
              "Records are presumed open. If any part of a request is denied, you'll get the reasons in writing "
              "(Wis. Stat. \u00a7\u00a7 19.35 and 19.37).",
              "Records can be looked at during the Clerk's regular access hours, or by appointment.",
              f"Bring or mail this form to the Town Clerk, {OFFICE}, or email it to {EMAIL}."]:
        f.para(t, gap=3)
    return f.finish()


FORMS = [("Dog-License-Application.pdf", build_dog),
         ("Operator-License-Application.pdf", build_operator),
         ("Accommodations-Permit-Application.pdf", build_accommodations),
         ("Short-Term-Rental-Tax-Quarterly-Return.pdf", build_quarterly),
         ("Driveway-Permit-Application.pdf", build_driveway),
         ("Public-Records-Request.pdf", build_records_request)]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default=OUT_DIR, help="folder for the PDFs (default forms/paper)")
    a = ap.parse_args()
    register_fonts()
    os.makedirs(a.out, exist_ok=True)
    d = today()
    for name, build in FORMS:
        path = os.path.join(a.out, name)
        pages = build(path, d)            # first pass counts the pages
        build(path, d, total=pages)       # second pass prints "Page 1 of 2"
        print(f"{name}: {pages} pages")


if __name__ == "__main__":
    main()
