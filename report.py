"""Natijalar PDF hisoboti (o'quvchi x skill jadvali)."""
from datetime import datetime
from pathlib import Path

from fpdf import FPDF

FONT_DIR = Path(__file__).resolve().parent / "fonts"
SKILLS = ("speaking", "reading", "listening", "writing")
TITLES = {"speaking": "Speaking", "reading": "Reading", "listening": "Listening", "writing": "Writing"}


def build_pdf(rows) -> bytes:
    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(True, margin=12)
    pdf.add_font("LS", "", str(FONT_DIR / "LiberationSans-Regular.ttf"))
    pdf.add_font("LS", "B", str(FONT_DIR / "LiberationSans-Bold.ttf"))
    pdf.add_page()
    pdf.set_font("LS", "B", 16)
    pdf.cell(0, 10, "BIS ENGLISH TASKS - Natijalar", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("LS", "", 9)
    pdf.cell(0, 6, f"Sana: {datetime.now():%Y-%m-%d %H:%M}   |   Topshirgan / jami topshiriq, (n) - tekshirilmagan",
             new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)

    widths = [8, 58, 30, 23, 23, 24, 24]
    heads = ["#", "O'quvchi", "Guruh"] + [TITLES[s] for s in SKILLS]

    def header():
        pdf.set_font("LS", "B", 10)
        pdf.set_fill_color(40, 70, 130)
        pdf.set_text_color(255, 255, 255)
        for w, h in zip(widths, heads):
            pdf.cell(w, 8, h, border=1, align="C", fill=True)
        pdf.ln()
        pdf.set_text_color(0, 0, 0)

    header()
    for i, r in enumerate(rows, 1):
        if pdf.get_y() > 275:
            pdf.add_page()
            header()
        pdf.set_font("LS", "", 10)
        pdf.cell(widths[0], 7, str(i), border=1, align="C")
        pdf.cell(widths[1], 7, r["name"][:32], border=1)
        pdf.cell(widths[2], 7, str(r["group"])[:16], border=1)
        for w, sk in zip(widths[3:], SKILLS):
            done, total, unch = r["skills"][sk]
            if total == 0:
                pdf.set_fill_color(235, 235, 235)
                txt = "-"
            elif done >= total:
                pdf.set_fill_color(200, 235, 200)
                txt = f"{done}/{total}"
            elif done == 0:
                pdf.set_fill_color(245, 205, 205)
                txt = f"{done}/{total}"
            else:
                pdf.set_fill_color(255, 240, 190)
                txt = f"{done}/{total}"
            if unch:
                txt += f" ({unch})"
            pdf.cell(w, 7, txt, border=1, align="C", fill=True)
        pdf.ln()
    pdf.ln(3)
    pdf.set_font("LS", "", 8)
    pdf.cell(0, 5, "Yashil: hammasi topshirilgan | Sariq: qisman | Qizil: hech narsa | (n): tekshirilmagan javoblar soni",
             new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())
