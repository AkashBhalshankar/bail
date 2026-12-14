"""Build the verification sheet for the seed authorities: data/seed_verification.html

For each authority it shows what the official dataset says (name, date, bench, SCR citation), the web
cross-check of the SCC citation recorded in data/seed_authorities.json, and the paragraphs of the stored
judgment that back the one-line proposition. It never marks anything verified: only the advocate does that
in the Research screen.

  python scripts/verify_seed.py
"""
import html
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config
from app.research.db import connect
from app.research.search import best_paragraph, get_paragraph

e = html.escape


def snippet(text: str, term: str, width: int = 320) -> str:
    m = re.search(re.escape(term.split()[0]), text, re.I)
    start = max(0, (m.start() if m else 0) - width // 3)
    return ("..." if start else "") + text[start:start + width].strip() + "..."


def main() -> None:
    seeds = json.loads((config.DATA_DIR / "seed_authorities.json").read_text(encoding="utf-8"))
    con = connect()
    rows = []
    for s in seeds:
        r = con.execute("SELECT * FROM judgments WHERE citation_alt = ? AND added_by = 'seed'", (s["citation_alt"],)).fetchone()
        if r and not r["verified"] and r["holding"] != s["use"]:
            con.execute("UPDATE judgments SET holding=? WHERE id=?", (s["use"], r["id"]))
            con.execute("UPDATE judg_fts SET holding=? WHERE judgment_id=?", (s["use"], r["id"]))
            con.commit()
        rows.append((s, r))

    out = []
    n_ok = n_missing = 0
    for s, r in rows:
        w = s.get("web_check")
        card = [f"<h2>{e(s['name'])}</h2>", f"<p class='cite'>{e(s['citation_alt'])} <span class='tag'>{e(s['status'])}</span></p>"]
        if not r:
            n_missing += 1
            card.append("<p class='bad'>Not in the official dataset. The advocate must supply the PDF and check the citation by hand.</p>")
            out.append("<section>" + "".join(card) + "</section>")
            continue
        card.append(
            "<table><tr><th>Official record</th><td>"
            f"{e(r['name'])}<br>{e(r['citation'] or '')} (SCR) &middot; decided {e(r['date'] or '?')} &middot; bench: {e(r['bench'] or '?')}"
            f"<br><a href='{e(r['source_url'] or '#')}'>official PDF</a></td></tr>"
        )
        if w:
            dec = w.get("decided")
            date_note = (
                "date not stated in the sources" if not dec
                else "matches the official date" if dec == r["date"]
                else f"official record says {e(str(r['date']))}"
            )
            verdict = {True: "Citation and case name match.", False: "MISMATCH.", "unclear": "<b class='bad'>UNRESOLVED.</b>"}[w["ok"]]
            card.append(
                "<tr><th>Web cross-check of the SCC citation</th><td>"
                f"{verdict} Decided {e(dec or '?')} ({date_note}); {e(w['bench'])}.<br>"
                f"{e(w['notes'])}<br><small>Secondary sources, not authoritative: "
                + " ".join(f"<a href='{e(u)}'>{i + 1}</a>" for i, u in enumerate(w["sources"]))
                + "</small></td></tr>"
            )
        else:
            card.append("<tr><th>Web cross-check of the SCC citation</th><td class='warn'>Not re-checked in this pass. Check the SCC citation against the report.</td></tr>")
        card.append(f"<tr><th>Proposition in the library</th><td>{e(r['holding'] or '')}</td></tr>")
        ev = []
        found_all = True
        for t in s.get("check_terms", []):
            pn = best_paragraph(con, r["id"], t)
            if pn is None:
                found_all = False
                ev.append(f"<li class='bad'>No paragraph mentions &ldquo;{e(t)}&rdquo;.</li>")
            else:
                ev.append(f"<li><b>&ldquo;{e(t)}&rdquo;</b>: para {pn}. <i>{e(snippet(get_paragraph(con, r['id'], pn) or '', t))}</i></li>")
        card.append(f"<tr><th>Evidence in the stored text</th><td><ul>{''.join(ev) or 'none defined'}</ul></td></tr>")
        card.append(
            "<tr><th>Advocate checks</th><td>&#9744; citation matches the official report &nbsp; &#9744; proposition is right "
            "&nbsp; &#9744; paragraph numbers right &nbsp; &#9744; not overruled or doubted<br>"
            f"<small>Status in the app: {'verified by ' + e(r['verified_by'] or '') + ' on ' + e(r['verified_at'] or '') if r['verified'] else 'NOT verified'}</small></td></tr></table>"
        )
        n_ok += bool(w and w["ok"] is True and found_all)
        out.append("<section>" + "".join(card) + "</section>")

    page = f"""<!doctype html><meta charset="utf-8"><title>Seed authorities: verification sheet</title>
<style>body{{font:15px/1.5 Georgia,serif;max-width:900px;margin:2rem auto;color:#1d2433;padding:0 1rem}}
h1{{color:#1f3a5f}}h2{{margin:0;color:#1f3a5f}}section{{border:1px solid #e4dccb;background:#fffdf8;padding:1rem 1.2rem;margin:1rem 0;border-radius:8px;page-break-inside:avoid}}
.cite{{margin:.2rem 0 .6rem;color:#6b7280}}.tag{{background:#e4dccb;border-radius:9px;padding:0 .5rem;font-size:12px}}
table{{border-collapse:collapse;width:100%}}th{{text-align:left;vertical-align:top;width:170px;padding:.4rem .6rem .4rem 0;color:#6b7280;font-weight:normal}}
td{{padding:.4rem 0;border-top:1px solid #e4dccb}}.bad{{color:#a63232}}.warn{{color:#a8571c}}ul{{margin:0;padding-left:1.1rem}}small{{color:#6b7280}}</style>
<h1>Seed authorities: verification sheet</h1>
<p>Generated from the local library and a web cross-check. <b>Nothing here is marked verified.</b> Read each judgment in the
official report, tick the boxes, then press &ldquo;Mark verified&rdquo; on the case in the Research screen.
{n_ok} of {len(rows)} passed the automated checks (citation matched on the web and every proposition term found in the text);
{n_missing} are not in the dataset. Dataset: Indian Supreme Court Judgments, CC-BY-4.0.</p>{''.join(out)}"""
    dest = config.DATA_DIR / "seed_verification.html"
    dest.write_text(page, encoding="utf-8")
    print(f"wrote {dest}: {n_ok}/{len(rows)} pass automated checks, {n_missing} missing")


if __name__ == "__main__":
    main()
