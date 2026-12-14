"""DOCX export of the draft. Takes the dict returned by generator.generate (possibly edited in the UI)."""
import io

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Pt

J, C, R, L = WD_ALIGN_PARAGRAPH.JUSTIFY, WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.LEFT


def _doc() -> Document:
    d = Document()
    for s in d.sections:
        s.left_margin = s.right_margin = Cm(3)
        s.top_margin = s.bottom_margin = Cm(2.5)
    st = d.styles["Normal"]
    st.font.name = "Times New Roman"
    st.font.size = Pt(12)
    return d


def _para(d, text, align=J, bold=False, label="", indent=0.0, space=8, size=None):
    p = d.add_paragraph()
    p.alignment = align
    p.paragraph_format.space_after = Pt(space)
    p.paragraph_format.line_spacing = 1.5 if align == J and not size else 1.15
    if label:
        p.paragraph_format.left_indent = Cm(indent + 1.0)
        p.paragraph_format.first_line_indent = Cm(-1.0)
        p.add_run(label + "\t")
    p.paragraph_format.left_indent = Cm(indent + (1.0 if label else 0))
    r = p.add_run(text)
    r.bold = bold
    if size:
        r.font.size = Pt(size)
    return p


def _blocks(d, blocks, size=None):
    for b in blocks:
        k, t, lab = b["kind"], b["text"], b.get("label", "")
        if k == "center_bold":
            _para(d, t, C, True, size=size)
        elif k == "title":
            _para(d, t, C, True, size=size)
        elif k == "heading":
            _para(d, t, L, True, size=size)
        elif k == "center":
            _para(d, t, C, size=size)
        elif k == "left":
            _para(d, t, L, size=size)
        elif k == "right":
            _para(d, t, R, size=size)
        elif k in ("numbered", "lettered", "bullet"):
            _para(d, t, J, label=lab, size=size)
        else:
            _para(d, t, J, size=size)


def _table(d, header, rows, size=10):
    t = d.add_table(rows=1, cols=len(header))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, h in enumerate(header):
        c = t.rows[0].cells[i]
        c.text = ""
        r = c.paragraphs[0].add_run(h)
        r.bold = True
        r.font.size = Pt(size)
    for row in rows:
        cells = t.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = ""
            cells[i].paragraphs[0].add_run(str(v if v is not None else "")).font.size = Pt(size)
    return t


def _authorities_table(d, draft):
    _para(d, "LIST OF AUTHORITIES RELIED ON", C, True)
    rows = [[f"[{a['n']}]", a["name"], a["citation"], a["para"] if a.get("para") else "", a["proposition"]] for a in draft["authorities"]]
    _table(d, ["Ref", "Case", "Citation", "Para", "Proposition"], rows)
    if draft.get("prosecution_authorities"):
        _para(d, "", L)
        _para(d, "AUTHORITIES THE PROSECUTION MAY RELY ON (for the advocate, not for filing)", L, True)
        _table(d, ["Ref", "Case", "Citation", "Note"],
               [[f"[{a['n']}]", a["name"], a["citation"], a["proposition"]] for a in draft["prosecution_authorities"]])


def petition_docx(draft: dict) -> bytes:
    d = _doc()
    _blocks(d, draft["petition"])
    if draft["authorities"]:
        d.add_page_break()
        _authorities_table(d, draft)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def note_docx(draft: dict) -> bytes:
    d = _doc()
    _blocks(d, draft["note"], size=11)
    d.add_paragraph()
    _para(d, "LIKELY OBJECTIONS AND REPLIES", L, True, size=11)
    _table(d, ["Objection", "Reply"], [[o["objection"], o["reply"]] for o in draft["objections"]], size=10)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()
