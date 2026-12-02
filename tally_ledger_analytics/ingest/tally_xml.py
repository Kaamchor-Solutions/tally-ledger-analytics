"""Reader for Tally's XML export (Tally Prime / Tally.ERP 9: Export > Day Book or vouchers, format XML).

Assumptions, from the standard export structure::

    ENVELOPE / BODY / IMPORTDATA / REQUESTDATA / TALLYMESSAGE / VOUCHER
        DATE                YYYYMMDD
        VOUCHERTYPENAME     (or the VCHTYPE attribute)
        VOUCHERNUMBER
        PARTYLEDGERNAME     (optional)
        NARRATION           (optional)
        ISCANCELLED, ISOPTIONAL   "Yes" vouchers are skipped
        ALLLEDGERENTRIES.LIST or LEDGERENTRIES.LIST
            LEDGERNAME, AMOUNT
        ALLINVENTORYENTRIES.LIST / ACCOUNTINGALLOCATIONS.LIST
            LEDGERNAME, AMOUNT          (item invoices: the purchase ledger line lives here)

- Tally signs amounts: negative is a debit, positive a credit. ``ISDEEMEDPOSITIVE``
  is not needed and not read.
- The "party" of a ledger line is what Tally prints as Particulars: the voucher's
  PARTYLEDGERNAME when it is another ledger, otherwise the largest line on the
  other side (Tally prints "(as per details)" there; the PDF reader resolves it the
  same way).
- LEDGER masters in the same file (``TALLYMESSAGE / LEDGER``, exported with "All
  Masters") give opening balances (OPENINGBALANCE, same sign rule) and parent
  groups. When masters are present, only ledgers under ``ingest.include_parents``
  (walking up GROUP masters when present), ``ingest.include_ledgers``, or the
  creditor ledgers named in ``party_ledgers`` are kept. Without masters every
  ledger is kept except ``ingest.exclude_ledgers``.
- With CLOSINGBALANCE on a master, it is used for the balance check; otherwise the
  closing balance is taken from the entries.
- Tally writes control characters as ``&#4;`` and similar, which XML forbids; they
  are removed before parsing. UTF-16 files (with BOM) are read too.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

from ..config import match_any
from ..contract import NO_NAME

CHAR_REF = re.compile(r"&#(x[0-9a-fA-F]+|\d+);")
BAD_CHR = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
LINE_TAGS = ("ALLLEDGERENTRIES.LIST", "LEDGERENTRIES.LIST")


def _text(el, tag, default="") -> str:
    x = el.find(tag)
    return (x.text or "").strip() if x is not None and x.text else default


def _amount(s: str) -> float:
    s = (s or "").strip()
    if not s:
        return 0.0
    # foreign-currency amounts look like "-$100.00 @ Rs 83.10/$ = -Rs 8310.00": take the last number
    nums = re.findall(r"-?\d[\d,]*\.?\d*", s)
    return float(nums[-1].replace(",", "")) if nums else 0.0


def _drop_control_ref(m: re.Match) -> str:
    v = m.group(1)
    code = int(v[1:], 16) if v[0] in "xX" else int(v)
    return "" if code < 32 and code not in (9, 10, 13) else m.group(0)


def _load(path: Path) -> ET.Element:
    raw = path.read_bytes()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = raw.decode("utf-16")
    else:
        text = raw.decode("utf-8-sig", errors="replace")
    text = BAD_CHR.sub("", CHAR_REF.sub(_drop_control_ref, text))
    text = re.sub(r"<\?xml[^>]*\?>", "", text, count=1)
    return ET.fromstring(text)


def _lines(v: ET.Element) -> list[tuple[str, float]]:
    out = []
    for tag in LINE_TAGS:
        for le in v.iter(tag):
            name = _text(le, "LEDGERNAME")
            if name:
                out.append((name, _amount(_text(le, "AMOUNT"))))
    for inv in v.iter("ALLINVENTORYENTRIES.LIST"):
        for al in inv.iter("ACCOUNTINGALLOCATIONS.LIST"):
            name = _text(al, "LEDGERNAME")
            if name:
                out.append((name, _amount(_text(al, "AMOUNT"))))
    return out


def read_xml(path: str | Path, ingest: dict | None = None, party_ledgers: dict | None = None) -> list[dict]:
    ingest = ingest or {}
    root = _load(Path(path))
    groups = {g.get("NAME") or _text(g, "NAME"): _text(g, "PARENT") for g in root.iter("GROUP")}
    masters = {}
    for m in root.iter("LEDGER"):
        name = m.get("NAME") or _text(m, "NAME.LIST/NAME") or _text(m, "NAME")
        if name:
            masters[name] = m

    def under(parent: str, wanted) -> bool:
        seen = set()
        while parent and parent not in seen:
            if match_any(parent, wanted):
                return True
            seen.add(parent)
            parent = groups.get(parent, "")
        return False

    keep_parents = ingest.get("include_parents") or []
    keep_names = list(ingest.get("include_ledgers") or []) + list((party_ledgers or {}).keys())
    exclude = ingest.get("exclude_ledgers") or []

    def wanted(name: str) -> bool:
        if match_any(name, exclude):
            return False
        if match_any(name, keep_names):
            return True
        if masters:
            m = masters.get(name)
            return m is not None and under(_text(m, "PARENT"), keep_parents)
        return True

    ledgers: dict[str, dict] = {}

    def ledger(name: str) -> dict:
        if name not in ledgers:
            m = masters.get(name)
            ob = -_amount(_text(m, "OPENINGBALANCE")) if m is not None else 0.0
            ledgers[name] = {"name": name, "opening": round(ob, 2), "closing": None, "closing_side": None,
                             "entries": []}
        return ledgers[name]

    # ledgers with masters come first, in master order, so empty ones still appear
    for name in masters:
        if wanted(name):
            ledger(name)

    for v in root.iter("VOUCHER"):
        if _text(v, "ISCANCELLED").lower() == "yes" or _text(v, "ISOPTIONAL").lower() == "yes":
            continue
        d = _text(v, "DATE")
        if not re.fullmatch(r"\d{8}", d):
            raise ValueError(f"voucher with an unreadable DATE {d!r}")
        date = f"{d[:4]}-{d[4:6]}-{d[6:]}"
        vtype = _text(v, "VOUCHERTYPENAME") or v.get("VCHTYPE", "")
        vch = _text(v, "VOUCHERNUMBER")
        party_ledger = _text(v, "PARTYLEDGERNAME")
        narr = _text(v, "NARRATION")
        lines = _lines(v)
        for name, amt in lines:
            if not wanted(name) or amt == 0:
                continue
            debit = amt < 0
            if party_ledger and party_ledger != name:
                party = party_ledger
            else:
                other = [(n, a) for n, a in lines if n != name and (a > 0 if debit else a < 0)]
                party = max(other, key=lambda x: abs(x[1]))[0] if other else NO_NAME
            e = {"date": date, "side": "Cr" if debit else "Dr", "party": party, "vtype": vtype, "vch": vch,
                 "debit": round(-amt, 2) if debit else 0.0, "credit": 0.0 if debit else round(amt, 2)}
            if narr:
                e["narration"] = narr
            ledger(name)["entries"].append(e)

    out = list(ledgers.values())
    for led in out:
        m = masters.get(led["name"])
        cb = _text(m, "CLOSINGBALANCE") if m is not None else ""
        if cb:
            bal = -_amount(cb)
        else:
            bal = round(led["opening"] + sum(e["debit"] - e["credit"] for e in led["entries"]), 2)
        led["closing"], led["closing_side"] = (abs(bal), "Dr" if bal > 0 else "Cr") if bal else (None, None)
    return out
