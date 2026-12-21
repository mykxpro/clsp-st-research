"""Render the dated review snapshot and its tables, without opening a solver."""

import csv
import json
import os
import re
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Paragraph, Table, TableStyle

HERE = Path(__file__).resolve().parent
OUT = Path(os.environ.get("TTM_OUTPUT", HERE.parents[1] / "reports/trigeiro-audit"))
W, H = A4
L = 43
B = W - 2 * L
INK = "#102F46"
BLUE = "#0065BD"
TEAL = "#007F76"
TEXT = "#203A4C"
LIGHT = "#EBF4FB"
MUTE = "#49677D"
LINE = "#D7E4ED"


def load(name):
    with (OUT / (name + ".csv")).open() as f:
        return list(csv.DictReader(f))


def markdown_table(rows):
    a = rows[:1] + [["---"] * len(rows[0])] + rows[1:]
    return "\n".join("| " + " | ".join(map(str, row)) + " |" for row in a)


def figdata(k):
    if k == "solver":
        z = load("feasibility_results")
        return [["Target", "Certified", "Verified"]] + [
            [
                f"{i}5%",
                sum(v["ttm"][5] == i and v["status"] == "optimal" for v in z),
                180,
            ]
            for i in "789"
        ]
    if k == "utilisation":
        z = {
            v["method"]: v for v in load("utilisation_summary") if v["target"] == "all"
        }
        return [["Metric", "Within one point", "Total"]] + [
            [n, int(z[j]["within_1pp"]), 540]
            for n, j in zip(
                [
                    "Production",
                    "Lot for lot",
                    "Design",
                    "Continuous EOQ",
                    "Checked plan",
                ],
                ["nominal", "lfl", "design", "continuous", "actual"],
            )
        ]
    z = load("period_profiles")
    return [["Period", "Low variability", "High variability"]] + [
        [j + 1, round(float(z[j]["mean"]), 2), round(float(z[j + 20]["mean"]), 2)]
        for j in range(20)
    ]


def para(s, size=10.6, bold=False, color=TEXT, lead=1.38):
    s = escape(s)
    s = re.sub(
        r"\[([^\]]+)\]\(([^)]+)\)", r'<link color="#0065BD" href="\2">\1</link>', s
    )
    return Paragraph(
        s,
        ParagraphStyle(
            "body",
            fontName="AGB" if bold else "AG",
            fontSize=size,
            leading=size * lead,
            textColor=HexColor(color),
        ),
    )


def label(c, x, y, txt, size=9, col=MUTE, bold=False, right=False):
    c.setFillColor(HexColor(col))
    c.setFont("AGB" if bold else "AG", size)
    (c.drawRightString if right else c.drawString)(x, y, txt)


def bar(c, x, y, w, h, col):
    c.setFillColor(HexColor(col))
    c.rect(x, y, w, h, stroke=0, fill=1)


def chart(c, k, y):
    rows = figdata(k)[1:]
    if k == "demand":
        for i, col in enumerate([BLUE, TEAL]):
            bar(c, L + 6 + i * 110, y - 8, 8, 8, col)
            label(
                c,
                L + 19 + i * 110,
                y - 8,
                ["Low variability", "High variability"][i],
                8.5,
            )
        for q in (0, 50, 100):
            yy = y - 87 + q * 0.6
            label(c, L + 20, yy - 3, str(q), 8, MUTE, right=True)
            bar(c, L + 28, yy, B - 28, 0.55, LINE)
        for i, row in enumerate(rows):
            x = L + 28 + (i + 0.5) * (B - 28) / 20
            for j in range(2):
                bar(c, x - 7 + j * 7.5, y - 87, 6.6, row[j + 1] * 0.6, [BLUE, TEAL][j])
            label(c, x - 3, y - 99, str(row[0]), 8)
        return 111
    for i, (name, count, total) in enumerate(rows):
        yy = y - 13 - i * 20
        label(c, L, yy, str(name), 9.2, TEXT, True)
        bar(c, L + 98, yy - 1, B - 171, 10, LIGHT)
        bar(
            c,
            L + 98,
            yy - 1,
            (B - 171) * count / total,
            10,
            TEAL if k == "utilisation" and i == 2 else BLUE,
        )
        label(c, W - L, yy, f"{count} / {total}", 9.2, INK, True, True)
    return 20 * len(rows) + 8


def build_table(block, scale):
    rows = [
        [v.strip() for v in line.strip("|").split("|")]
        for line in block.splitlines()
        if not line.startswith("|---")
    ]
    sz = 9.4 * scale
    widths = [
        max(
            pdfmetrics.stringWidth(s, "AGB" if i == 0 else "AG", sz)
            for i, s in enumerate(col)
        )
        + 17
        for col in zip(*rows)
    ]
    if sum(widths) > B:
        # Keep small numeric columns intact, let the longest text wrap.
        over = sum(widths) - B
        while over > 0.01:
            idx = widths.index(max(widths))
            d = min(1.0, over)
            widths[idx] -= d
            over -= d
    else:
        widths = [v + (B - sum(widths)) / len(widths) for v in widths]
    t = Table(
        [
            [para(s, sz, i == 0, "#FFFFFF" if not i else TEXT, 1.2) for s in row]
            for i, row in enumerate(rows)
        ],
        colWidths=widths,
    )
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), HexColor(INK)),
                (
                    "ROWBACKGROUNDS",
                    (0, 1),
                    (-1, -1),
                    [HexColor("#EFF5F9"), HexColor("#F9FBFD")],
                ),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 5 * scale),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5 * scale),
            ]
        )
    )
    return t


def render(c, blocks, scale, draw):
    y = H - 78
    for s in blocks:
        if s.startswith("[CHART"):
            name = s.split()[1][:-1]
            y -= (
                chart(c, name, y)
                if draw
                else {"solver": 68, "utilisation": 108, "demand": 111}[name]
            )
            continue
        quote = s.startswith("> ")
        if s.startswith("# "):
            obj = para(s[2:], 24 * scale, True, INK, 1.14)
            y -= 2
        elif s.startswith("## "):
            obj = para(s[3:], 13.2 * scale, True, BLUE, 1.17)
            y -= 5 * scale
        elif s.startswith("|"):
            obj = build_table(s, scale)
        elif quote:
            obj = para(s[2:], 10.5 * scale, True, INK, 1.35)
        else:
            obj = para(s, 10.75 * scale, False, TEXT, 1.36)
        h = obj.wrap(B - (26 if quote else 0), 800)[1]
        if quote:
            if draw:
                bar(c, L, y - h - 19, B, h + 19, LIGHT)
                bar(c, L, y - h - 19, 3, h + 19, TEAL)
            y -= 10
        y -= h
        if draw:
            obj.drawOn(c, L + (13 if quote else 0), y)
        if quote:
            y -= 9
        y -= 10 * scale
    return y


def main():
    summary = json.loads((OUT / "audit_summary.json").read_bytes())
    # A changed scientific result requires a new interpretation.
    if (
        summary["final_status"] != {"optimal": 171, "feasible_unproven": 369}
        or summary["eligible"] != 108
        or summary["design_floor_matches"] != 540
    ):
        raise ValueError("This dated snapshot needs revision for the new results.")
    raw = (HERE / "assessment.md").read_text().strip()
    pages = re.split(r"\n\n(?=# )", raw)
    md = re.sub(r"\[CHART (\w+)\]", lambda m: markdown_table(figdata(m[1])), raw)
    (OUT / "dataset_audit.md").write_text(
        "# Experiment 02 | Trigeiro Phase III dataset audit\n\n19 December 2026 · CLSP-ST · Historical records only\n\n"
        + md
        + "\n"
    )
    (OUT / "computational_assessment.md").write_text(
        "# Computational assessment | 19 December 2026\n\n"
        + next(s for s in pages if s.startswith("# Computational"))
        + "\n\n"
        + (HERE / "computing.md").read_text()
    )
    for name, file, std in [
        ("AG", "Arial", "Helvetica"),
        ("AGB", "Arial Bold", "Helvetica-Bold"),
    ]:
        p = Path("/System/Library/Fonts/Supplemental") / (file + ".ttf")
        if p.exists():
            pdfmetrics.registerFont(TTFont(name, str(p)))
        else:
            pdfmetrics.registerFont(pdfmetrics.Font(name, std, "WinAnsiEncoding"))
    c = Canvas(str(OUT / "dataset_audit.pdf"), pagesize=A4)
    c.setTitle("Experiment 02 | Trigeiro Phase III dataset audit")
    c.setAuthor("CLSP-ST research | Historical dataset audit")
    sections = [
        "DECISION",
        "SOURCE",
        "DESIGN",
        "DEMAND",
        "PARAMETERS",
        "RECONSTRUCTION",
        "UTILISATION",
        "SENSITIVITY",
        "FORMULATION",
        "VALIDATION",
        "ORIGINALITY",
        "DEPENDENCE",
        "RESOURCES",
        "RECOMMENDATIONS",
        "EVIDENCE",
    ]
    assert len(pages) == len(sections)
    for i, page in enumerate(pages):
        blocks = page.strip().split("\n\n")
        c.bookmarkPage(str(i))
        c.addOutlineEntry(blocks[0][2:], str(i))
        bar(c, L, H - 35, 36, 4, BLUE)
        bar(c, L + 37, H - 35, 12, 4, TEAL)
        label(
            c,
            L,
            H - 54,
            "EXPERIMENT 02    /    TRIGEIRO PHASE III    /    DATASET AUDIT",
            9,
            BLUE,
            True,
        )
        label(c, W - L, H - 54, sections[i], 9, TEAL, True, True)
        scale = 1.07
        while render(c, blocks, scale, False) < 51:
            scale -= 0.01
        assert scale > 0.79, (i, scale)
        bottom = render(c, blocks, scale, True)
        bar(c, L, 43, B, 0.6, LINE)
        label(
            c,
            L,
            28,
            "CLSP-ST    /    PRE-EXPERIMENTAL REVIEW                                     19 DEC 2026",
            8,
            MUTE,
            True,
        )
        label(c, W - L, 28, f"{i + 1:02}   /   {len(pages)}", 9, BLUE, True, True)
        print(i + 1, round(scale, 2), round(bottom))
        c.showPage()
    c.save()


if __name__ == "__main__":
    main()
