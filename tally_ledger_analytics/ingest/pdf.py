"""Reader for Tally's "Ledger Account" PDF print (needs PyMuPDF: ``pip install 'tally-ledger-analytics[pdf]'``).

The reader works on word positions. It targets the layout of Tally's standard A4
ledger print, in two forms: the normal print, and the "detailed" print (with
narration lines), which Tally shifts to the left. Column x-coordinates differ between
Tally versions, print settings and PDF printers, so every coordinate is a setting
(``ingest.pdf`` in config.yaml); see ``DEFAULT_LAYOUT`` for the names.

Each ledger's entries are added up and compared with the printed closing balance.
The CLI reports any ledger that does not agree, which is how you know the
coordinates need tuning.

How a page is read:
- A ledger's first page has the company header; "E-Mail" is within its first four
  text rows, and the ledger name is the text between that row and "Ledger Account".
  Pages without it continue the previous ledger.
- The column header row is the one with the word "Date".
- An entry starts at a row with a "Cr"/"Dr" marker at the marker x position. Text
  below it, until the next entry, is the continued party name (normal print) or
  detail and narration lines (detailed print).
- An amount ending left of ``credit_x1`` is a debit; at or right of it, a credit.
"""
from __future__ import annotations

import datetime
import re
from pathlib import Path

from ..contract import NO_NAME

AMT = re.compile(r"^\d[\d,]*\.\d\d$")
DATE = re.compile(r"^\d{1,2}-[A-Z][a-z]{2}-\d\d$")

DEFAULT_LAYOUT = {
    # x (left edge) below which the "Date" header means the detailed print
    "detailed_date_x": 56,
    # amounts: words that look like amounts and start right of this x
    "amount_x0": 400,
    # an amount whose right edge is at or beyond this x is in the Credit column
    "credit_x1": 520,
    # voucher number words start left of this x
    "vch_x_max": 446,
    "normal": {"marker_x": 102, "party_x": 114, "vtype_x": 234, "vch_x": 340},
    "detailed": {"marker_x": 88, "party_x": 99, "vtype_x": 305, "vch_x": 400, "narration_x": 145,
                 "detail_name_x_max": 255},
    "date_format": "%d-%b-%y",
}


def _layout(over: dict) -> dict:
    lay = {**DEFAULT_LAYOUT, **{k: v for k, v in over.items() if not isinstance(v, dict)}}
    for k in ("normal", "detailed"):
        lay[k] = {**DEFAULT_LAYOUT[k], **(over.get(k) or {})}
    return lay


def num(s: str) -> float:
    return float(s.replace(",", ""))


def page_rows(page) -> dict:
    rows: dict = {}
    for x0, y0, x1, _y1, w, *_ in page.get_text("words"):
        rows.setdefault(round(y0), []).append((x0, x1, w))
    return {y: sorted(v) for y, v in rows.items()}


def read_pdf(path: str | Path, layout: dict | None = None) -> list[dict]:
    try:
        import pymupdf
    except ImportError as e:  # pragma: no cover
        raise SystemExit("The PDF reader needs PyMuPDF: pip install 'tally-ledger-analytics[pdf]'") from e
    lay = _layout(layout or {})
    doc = pymupdf.open(str(path))
    ledgers: list[dict] = []
    cur = None
    cur_date = None
    for pno, page in enumerate(doc, 1):
        rows = page_rows(page)
        ys = sorted(rows)
        if not ys:
            continue
        text = {y: " ".join(w for _, _, w in rows[y]) for y in ys}
        first = any("E-Mail" in text[y] for y in ys[:4])
        if first:
            la = next(y for y in ys if text[y].startswith("Ledger Account"))
            em = next(y for y in ys if "E-Mail" in text[y])
            name = " ".join(text[y] for y in ys if em < y < la).strip()
            cur = {"name": name, "pages": [pno], "entries": [], "closing": None, "closing_side": None,
                   "opening": 0.0}
            ledgers.append(cur)
            cur_date = None
        elif cur is None:
            raise ValueError(f"page {pno}: no ledger header found before this page")
        else:
            cur["pages"].append(pno)
        hdr = next((y for y in ys if any(w == "Date" for _, _, w in rows[y])), None)
        if hdr is None:
            raise ValueError(f"page {pno}: no column header row (a row with the word 'Date')")
        detailed = min(x0 for x0, _, w in rows[hdr] if w == "Date") < lay["detailed_date_x"]
        col = lay["detailed"] if detailed else lay["normal"]
        ax, p0, p1, v1 = col["marker_x"], col["party_x"], col["vtype_x"], col["vch_x"]
        stop_rows = [y for y in ys if "Closing Balance" in text[y] or "Carried Over" in text[y]]
        stop = min(stop_rows) - 5 if stop_rows else 10 ** 6
        anchors = [y for y in ys if hdr < y < stop
                   and any(w in ("Cr", "Dr") and abs(x0 - ax) < 4 for x0, _, w in rows[y])]
        for y in ys:
            if "Opening Balance" in text[y]:
                x1, a = next((x1, w) for x0, x1, w in rows[y] if AMT.match(w))
                cur["opening"] = num(a) if x1 < lay["credit_x1"] else -num(a)
                anchors = [k for k in anchors if abs(k - y) > 3]
        for i, y in enumerate(anchors):
            side = next(w for x0, _, w in rows[y] if w in ("Cr", "Dr") and abs(x0 - ax) < 4)
            date = next((w for x0, _, w in rows[y] if x0 < ax - 3 and DATE.match(w)), None)
            if date:
                cur_date = datetime.datetime.strptime(date, lay["date_format"]).date().isoformat()
            if cur_date is None:
                raise ValueError(f"page {pno}: entry with no date at y={y}")
            amts = [(x1, w) for x0, x1, w in rows[y] if AMT.match(w) and x0 > lay["amount_x0"]]
            vch = " ".join(w for x0, _x1, w in rows[y] if v1 - 40 < x0 < lay["vch_x_max"] and not AMT.match(w))
            nxt = anchors[i + 1] if i + 1 < len(anchors) else stop
            party, vtype, details, narr = [], [], [], []
            for yy in ys:
                if not (y - 3 <= yy < nxt - 3) or yy <= hdr + 3:
                    continue
                if "Brought Forward" in text[yy]:
                    continue
                r = rows[yy]
                if detailed and yy > y + 3:
                    if all(AMT.match(w) for _, _, w in r):
                        continue  # page total line
                    if r[0][0] >= col["narration_x"]:
                        narr.append(text[yy])
                    else:
                        nm = " ".join(w for x0, _, w in r if x0 < col["detail_name_x_max"])
                        am = next((w for _, _, w in r if AMT.match(w)), None)
                        if am or not details:
                            details.append([nm, num(am) if am else 0.0])
                        else:
                            details[-1][0] += " " + nm
                    continue
                for x0, _x1, w in r:
                    if p0 <= x0 < p1 and not (abs(yy - y) <= 3 and abs(x0 - ax) < 4):
                        party.append(w)
                    elif p1 <= x0 < v1 and yy <= y + 3:
                        vtype.append(w)
            if len(amts) > 1:
                raise ValueError(f"page {pno} y {y}: more than one amount on an entry row: {amts}")
            # Tally prints no amount for a zero-value line
            x1, a = amts[0] if amts else (0, "0.00")
            vt = " ".join(vtype)
            vt = "Purchase" if vt.upper().startswith("PURCHASE") else vt
            pname = " ".join(party).replace("’", "'").strip()
            if pname == "(as per details)":
                # Tally prints this when one entry has several lines on the other side; take the largest
                real = [d for d in details if not d[0].startswith("TDS")]
                pname = max(real, key=lambda d: d[1])[0] if real else pname
            e = {"date": cur_date, "side": side, "party": pname or NO_NAME, "vtype": vt, "vch": vch,
                 "debit": num(a) if x1 < lay["credit_x1"] else 0.0,
                 "credit": num(a) if x1 >= lay["credit_x1"] else 0.0, "page": pno}
            if narr:
                e["narration"] = " ".join(narr)
            cur["entries"].append(e)
        for y in ys:
            if "Closing Balance" in text[y]:
                for yy in (y, y + 1, y - 1):
                    a = [(x1, w) for x0, x1, w in rows.get(yy, []) if AMT.match(w)]
                    if a:
                        cur["closing"] = num(a[0][1])
                        # the closing amount is printed on the opposite side to balance the account
                        cur["closing_side"] = "Dr" if a[0][0] >= lay["credit_x1"] else "Cr"
    return ledgers
