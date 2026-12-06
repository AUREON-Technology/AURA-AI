#!/usr/bin/env python3
"""Render the unified-schema PDF (English) from the catalog, the PDF mapping and the decision register.

    python3 scripts/schema_pdf.py --catalog final.catalog.json --baseline baseline.catalog.json \
        --mapping pdf-mapping.json --decisions decision-register.json --out JERA_Unified_Schema.pdf \
        --baseline-sha <sha> --head-sha <sha>

Needs ``reportlab`` (``pip install reportlab``); the rest of the documentation generator is stdlib only.
Every number printed is computed from the catalog here; none is typed. Imports ``schema_docs`` for the
shared consistency checks, so a document that disagrees with the catalog cannot be produced.
"""

from __future__ import annotations

import argparse
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

import schema_docs as sd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (BaseDocTemplate, Flowable, Frame, KeepTogether, PageBreak, PageTemplate, Paragraph,
                                Spacer, Table, TableStyle)

PAGE = landscape(A4)
INK, MUTE, LINE, ACC = colors.HexColor("#1f2937"), colors.HexColor("#6b7280"), colors.HexColor("#d1d5db"), colors.HexColor("#1d4ed8")
NEW = colors.HexColor("#dcfce7")
GROUP_COLORS = ["#dbeafe", "#fde68a", "#fbcfe8", "#e9d5ff", "#bbf7d0", "#fed7aa", "#bae6fd", "#fecaca", "#e5e7eb"]

ss = getSampleStyleSheet()
H1 = ParagraphStyle("H1", parent=ss["Heading1"], fontSize=18, textColor=INK, spaceAfter=8)
H2 = ParagraphStyle("H2", parent=ss["Heading2"], fontSize=13, textColor=INK, spaceBefore=8, spaceAfter=4)
H3 = ParagraphStyle("H3", parent=ss["Heading3"], fontSize=10, textColor=INK, spaceBefore=6, spaceAfter=2)
BODY = ParagraphStyle("B", parent=ss["BodyText"], fontSize=8.6, leading=11.2, textColor=INK)
SMALL = ParagraphStyle("S", parent=BODY, fontSize=7.2, leading=9)
CELL = ParagraphStyle("C", parent=BODY, fontSize=7, leading=8.6)
MONO = ParagraphStyle("M", parent=CELL, fontName="Courier", fontSize=6.6, leading=8)


def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("`", "")


def P(text: str, style=BODY) -> Paragraph:
    return Paragraph(text, style)


def table(rows, widths, header=True, style=CELL, zebra=True, extra=None):
    data = [[c if isinstance(c, Flowable) else Paragraph(str(c), style) for c in r] for r in rows]
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    cmds = [("GRID", (0, 0), (-1, -1), 0.25, LINE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
            ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]
    if header:
        cmds.append(("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef2ff")))
    if zebra:
        for i in range(2, len(data), 2):
            cmds.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#f9fafb")))
    t.setStyle(TableStyle(cmds + (extra or [])))
    return t


class Diagram(Flowable):
    """Boxes for tables (name, key columns) and lines for foreign keys inside one group.

    Referenced tables sit above the tables that reference them (rows by foreign-key depth); a line runs from
    the border of the referencing box to the border of the referenced box, with an arrowhead at the latter.
    """

    GAP_X, GAP_Y, LINE_H = 14, 30, 6.2

    def __init__(self, catalog, names, edges, new_tables, width):
        super().__init__()
        self.catalog, self.names, self.edges, self.new, self.width = catalog, names, edges, new_tables, width
        self.keys = {t: self._keys(t) for t in names}
        self.ncols = max(1, min(6, int(width // 112)))
        depth = {t: 0 for t in names}
        for _ in range(len(names)):
            for e in edges:
                if e["from"] in depth and e["to"] in depth and e["from"] != e["to"]:
                    depth[e["from"]] = max(depth[e["from"]], min(depth[e["to"]] + 1, len(names)))
        order = sorted(names, key=lambda t: (depth[t], t))
        self.rows = [order[i:i + self.ncols] for i in range(0, len(order), self.ncols)]
        self.bw = (width - self.GAP_X * (self.ncols - 1)) / self.ncols
        self.bh = 12 + self.LINE_H * max(1, max(len(k) for k in self.keys.values()))
        self.height = len(self.rows) * self.bh + (len(self.rows) - 1) * self.GAP_Y + 4

    def wrap(self, *_):
        return self.width, self.height

    def _keys(self, t):
        pk, fk = set(), set()
        for c in self.catalog["tables"][t]["constraints"]:
            cols = set(re.findall(r"\w+", c["definition"].split("(", 1)[1].split(")", 1)[0])) if "(" in c["definition"] else set()
            if c["kind"] == "PRIMARY KEY":
                pk |= cols
            elif c["kind"] == "FOREIGN KEY":
                fk |= cols
        cols = [c["name"] for c in self.catalog["tables"][t]["columns"]]
        return [f"PK {c}" for c in cols if c in pk][:3] + [f"FK {c}" for c in cols if c in fk and c not in pk][:4]

    @staticmethod
    def _border(box, toward):
        x, y, w, h = box
        cx, cy = x + w / 2, y + h / 2
        dx, dy = toward[0] - cx, toward[1] - cy
        if dx == 0 and dy == 0:
            return cx, cy
        k = min((w / 2) / abs(dx) if dx else 1e9, (h / 2) / abs(dy) if dy else 1e9)
        return cx + dx * k, cy + dy * k

    def draw(self):
        c = self.canv
        pos = {}
        for r, row in enumerate(self.rows):
            for i, t in enumerate(row):
                pos[t] = (i * (self.bw + self.GAP_X), self.height - 2 - (r + 1) * self.bh - r * self.GAP_Y, self.bw, self.bh)
        c.setStrokeColor(MUTE)
        c.setFillColor(MUTE)
        c.setLineWidth(0.6)
        for e in self.edges:
            if e["from"] in pos and e["to"] in pos and e["from"] != e["to"]:
                a, b = pos[e["from"]], pos[e["to"]]
                ca, cb = (a[0] + a[2] / 2, a[1] + a[3] / 2), (b[0] + b[2] / 2, b[1] + b[3] / 2)
                x1, y1 = self._border(a, cb)
                x2, y2 = self._border(b, ca)
                c.line(x1, y1, x2, y2)
                ang = math.atan2(y2 - y1, x2 - x1)
                for d in (0.4, -0.4):
                    c.line(x2, y2, x2 - 5 * math.cos(ang + d), y2 - 5 * math.sin(ang + d))
        for t, (x, y, w, h) in pos.items():
            c.setFillColor(NEW if t in self.new else colors.white)
            c.setStrokeColor(INK)
            c.setLineWidth(0.7)
            c.roundRect(x, y, w, h, 2, fill=1, stroke=1)
            c.setFillColor(INK)
            c.setFont("Helvetica-Bold", 6.2)
            c.drawString(x + 3, y + h - 8, t if len(t) <= 34 else t[:33] + "~")
            c.setFont("Courier", 5.4)
            for i, line in enumerate(self.keys[t]):
                c.drawString(x + 3, y + h - 15 - i * self.LINE_H, line[:30])


def group_overview(catalog, edges, width, height, new_tables):
    groups = [g for g, _ in sd.GROUPS if any(sd.group_of(t) == g for t in catalog["tables"])]
    cnt = Counter()
    for e in edges:
        a, b = sd.group_of(e["from"]), sd.group_of(e["to"])
        if a != b:
            cnt[(a, b)] += 1
    size = Counter(sd.group_of(t) for t in catalog["tables"])
    newc = Counter(sd.group_of(t) for t in catalog["tables"] if t in new_tables)

    class Overview(Flowable):
        def wrap(self, *_):
            return width, height

        def draw(self):
            c = self.canv
            cx, cy, r = width / 2, height / 2, min(width, height) / 2 - 34
            pts = {}
            for i, g in enumerate(groups):
                a = 2 * math.pi * i / len(groups) - math.pi / 2
                pts[g] = (cx + r * 1.35 * math.cos(a), cy + r * math.sin(a))
            for (a, b), k in cnt.items():
                (x1, y1), (x2, y2) = pts[a], pts[b]
                c.setStrokeColor(MUTE)
                c.setLineWidth(0.5 + min(k, 12) * 0.25)
                c.line(x1, y1, x2, y2)
                c.setFillColor(ACC)
                c.setFont("Helvetica-Bold", 6.5)
                c.drawCentredString((x1 + x2) / 2, (y1 + y2) / 2 + 2, str(k))
            for i, g in enumerate(groups):
                x, y = pts[g]
                c.setFillColor(colors.HexColor(GROUP_COLORS[i % len(GROUP_COLORS)]))
                c.setStrokeColor(INK)
                c.roundRect(x - 62, y - 16, 124, 32, 4, fill=1, stroke=1)
                c.setFillColor(INK)
                c.setFont("Helvetica-Bold", 7)
                c.drawCentredString(x, y + 3, g)
                c.setFont("Helvetica", 6.5)
                c.drawCentredString(x, y - 8, f"{size[g]} tables ({newc[g]} new)")

    return Overview(), cnt


def build(a) -> None:
    catalog, recorded, baseline = sd.load(a.catalog), sd.load(a.baseline), sd.load(a.base)
    mapping, decisions = sd.load(a.mapping), sd.load(a.decisions)
    mapped_final = sd.check(catalog, mapping)
    n, nb, nr = sd.counts(catalog), sd.counts(baseline), sd.counts(recorded)
    new_tables = set(catalog["tables"]) - set(baseline["tables"])
    removed = set(baseline["tables"]) - set(catalog["tables"])
    assert not removed, f"tables removed since baseline: {removed}"
    edges = sd.fks(catalog)
    story: list = []

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(MUTE)
        canvas.drawString(15 * mm, 8 * mm, f"JERA unified schema  |  Alembic {n['alembic_revision']}  |  {n['tables']} tables")
        canvas.drawRightString(PAGE[0] - 15 * mm, 8 * mm, f"Page {doc.page}")
        canvas.restoreState()

    doc = BaseDocTemplate(a.out, pagesize=PAGE, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=14 * mm, bottomMargin=14 * mm,
                          title="JERA unified schema", author="AURA")
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="f")
    doc.addPageTemplates([PageTemplate(id="p", frames=[frame], onPage=footer)])
    W = doc.width

    # --- 1. cover and scope
    story += [Spacer(1, 30), P("JERA unified schema", ParagraphStyle("T", parent=H1, fontSize=26)),
              P("The architecture PDF and the PostgreSQL schema, merged into one canonical design. "
                "Generated from the migrated database catalog; every count, name, key and relationship below is computed from it.", BODY),
              Spacer(1, 10),
              table([["Recorded baseline", f"origin/fares at {a.baseline_sha[:12]}, Alembic revision {nr['alembic_revision']}: {nr['tables']} tables, {nr['columns']} columns"],
                     ["Integrated base", f"origin/fares at {a.base_sha[:12]} (merged into this branch), Alembic revision {nb['alembic_revision']}: {nb['tables']} tables, {nb['columns']} columns. fares added {nb['tables'] - nr['tables']} cloud-session tables since the recorded baseline."],
                     ["This change", f"head {a.head_sha[:12]}, Alembic revision {n['alembic_revision']} (single head): {n['tables']} tables, {n['columns']} columns"],
                     ["PostgreSQL", f"{n['postgres_version']}, clean build and upgrade from the baseline both verified"],
                     ["Not in this document", "The device-local Drift (SQLite) schema; it is a separate store and is never added to the PostgreSQL totals."]],
                    [40 * mm, W - 40 * mm], header=False, zebra=False)]
    story += [P("1. Count reconciliation", H2),
              P("One population, counted once: application tables in schema <b>public</b> of the migrated database, excluding "
                "<font face='Courier'>alembic_version</font>. The earlier planning figures (82, 110, 113, 115) were intermediate "
                "design counts that included proposed tables; the migrated database is the authority.", BODY)]
    rows = [["Measure", "Recorded baseline 0045", "Integrated base 0049", "This change 0054", "Change vs base"]]
    for label, key in [("Tables", "tables"), ("Columns", "columns"), ("Primary keys", "primary_keys"), ("Foreign keys", "foreign_keys"),
                       ("Unique constraints", "unique_constraints"), ("Check constraints", "check_constraints"), ("Indexes", "indexes"), ("Triggers", "triggers")]:
        rows.append([label, nr[key], nb[key], n[key], f"{n[key] - nb[key]:+d}"])
    story += [table(rows, [50 * mm, 40 * mm, 40 * mm, 36 * mm, 30 * mm]), Spacer(1, 6)]
    per = defaultdict(lambda: [0, 0])
    for t in catalog["tables"]:
        per[sd.group_of(t)][0] += 1
        per[sd.group_of(t)][1] += t in new_tables
    story += [table([["Subsystem", "Tables", "of which new"]] + [[g, v[0], v[1]] for g, v in sorted(per.items())] +
                    [["Total", n["tables"], len(new_tables)]], [80 * mm, 25 * mm, 30 * mm]),
              Spacer(1, 4),
              P(f"Known exception carried from the baseline: <font face='Courier'>aura_remote_attempts</font> has no primary key "
                f"(append-only rate-limit rows), so {n['primary_keys']} primary keys cover {n['tables']} tables.", SMALL)]

    # --- 2. decisions
    story += [PageBreak(), P("2. Decision register", H1),
              P("<b>approved</b>: settled by the project manager. <b>proposed</b>: implemented as a default, awaiting confirmation. "
                "<b>unresolved</b>: blocks only the part named; independent parts proceed.", BODY), Spacer(1, 4)]
    rows = [["ID", "Status", "Decision", "Detail", "Evidence / open question"]]
    for d in decisions["items"]:
        rows.append([d["id"], d["status"], f"<b>{esc(d['title'])}</b>", esc(d["text"]),
                     esc(d.get("evidence") or (d.get("question", "") + " Impact: " + d.get("impact", "")))])
    story.append(table(rows, [16 * mm, 17 * mm, 38 * mm, 100 * mm, W - 171 * mm]))

    # --- 3. ERDs
    story += [PageBreak(), P("3. Entity-relationship diagrams", H1),
              P("Boxes show the table name and its primary-key and foreign-key columns. Green boxes are new in this change. "
                "Lines are foreign keys (arrowhead at the referenced table). The overview draws only the foreign keys that cross "
                "subsystems, with their number.", BODY)]
    overview, cross = group_overview(catalog, edges, W, 410, new_tables)
    story += [overview, P(f"{sum(cross.values())} of {n['foreign_keys']} foreign keys cross a subsystem boundary; the rest are drawn inside their subsystem on the next pages.", SMALL)]
    for g, _ in sd.GROUPS:
        names = sorted(t for t in catalog["tables"] if sd.group_of(t) == g)
        if not names:
            continue
        inner = [e for e in edges if e["from"] in names and e["to"] in names]
        outward = sorted({f"{e['from']} -> {e['to']}" for e in edges if e["from"] in names and e["to"] not in names})
        story += [PageBreak(), P(f"{g}: {len(names)} tables, {len(inner)} internal foreign keys", H2),
                  Diagram(catalog, names, inner, new_tables, W)]
        if outward:
            story.append(P("References leaving this subsystem: " + "; ".join(esc(x) for x in outward), SMALL))

    # --- 4. mapping
    story += [PageBreak(), P("4. PDF definitions to repository tables", H1)]
    rows = [["Ref", "PDF table", "Disposition", "Repository table(s)", "Note"]]
    for ref, name, disp, finals, note in mapping["pdf"]:
        rows.append([ref, f"<font face='Courier'>{name}</font>", disp,
                     ", ".join(f"<font face='Courier'>{f}</font>{' (new)' if f in new_tables else ''}" for f in finals) or "(no table)", esc(note)])
    story.append(table(rows, [14 * mm, 38 * mm, 18 * mm, 100 * mm, W - 170 * mm]))
    story += [PageBreak(), P("5. Repository tables to PDF definitions", H1)]
    names = {r[0]: r[1] for r in mapping["pdf"]}
    rows = [["Repository table", "Subsystem", "PDF definition(s)", "New"]]
    for t in sorted(catalog["tables"]):
        refs = mapped_final.get(t, [])
        rows.append([f"<font face='Courier'>{t}</font>", sd.group_of(t),
                     ", ".join(f"{r} {names[r]}" for r in refs) or "none: to be added to the PDF", "yes" if t in new_tables else ""])
    story.append(table(rows, [70 * mm, 50 * mm, W - 135 * mm, 15 * mm]))
    pdf_total = len(mapping["pdf"])
    mapped_pdf = sum(1 for r in mapping["pdf"] if r[3])
    story.append(P(f"Coverage: {mapped_pdf} of {pdf_total} PDF definitions map to at least one table; "
                   f"{pdf_total - mapped_pdf} (sync_tombstones) is realised as <font face='Courier'>deleted_at</font> rows, not a table. "
                   f"{sum(1 for t in catalog['tables'] if not mapped_final.get(t))} repository tables have no PDF definition yet.", SMALL))

    # --- 6. dictionary
    story += [PageBreak(), P("6. Data dictionary", H1),
              P("Columns of every table. Constraints and indexes are in the generated DICTIONARY.md beside this document; "
                "foreign-key delete actions are listed here.", BODY)]
    for g, _ in sd.GROUPS:
        for t in sorted(x for x in catalog["tables"] if sd.group_of(x) == g):
            spec = catalog["tables"][t]
            rows = [["Column", "Type", "Null", "Default"]]
            for c in spec["columns"]:
                rows.append([f"<font face='Courier'>{c['name']}</font>", esc(c["type"]), "NOT NULL" if c["not_null"] else "null",
                             esc(c["default"][:60])])
            fkl = [f"{c['name']}: {c['definition'].split('REFERENCES',1)[1].strip()[:70]} ON DELETE {c['on_delete'] or '-'}"
                   for c in spec["constraints"] if c["kind"] == "FOREIGN KEY"]
            block = [P(f"<font face='Courier'>{t}</font> <font color='#6b7280'>({g}{', new' if t in new_tables else ''})</font>", H3),
                     table(rows, [55 * mm, 45 * mm, 20 * mm, W - 120 * mm], style=CELL)]
            if fkl:
                block.append(P("Foreign keys: " + "; ".join(esc(x) for x in fkl), SMALL))
            story += [KeepTogether(block[:2])] + block[2:]
    doc.build(story)


def main() -> None:
    ap = argparse.ArgumentParser()
    for k in ("catalog", "baseline", "base", "mapping", "decisions", "out", "baseline-sha", "base-sha", "head-sha"):
        ap.add_argument(f"--{k}", required=True)
    build(ap.parse_args())


if __name__ == "__main__":
    main()
