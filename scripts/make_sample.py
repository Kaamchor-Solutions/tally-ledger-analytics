#!/usr/bin/env python3
"""Write the synthetic sample: an invented trading company's year of expense ledgers.

Everything here is made up: the company, the parties, the amounts. The data is
seeded, so the output is the same on every run. It has planted patterns for each
rule (duplicates, a monthly spike, a year-end spike, a concentration, entries with
no named party, a reused voucher number, a copied narration, a contract-plus-repair
overlap, low returns, two near-identical bills).

The same ledgers are written three ways, in the shapes the readers expect:
  examples/sample.csv   ledger lines with a header row
  examples/sample.xml   Tally XML (ENVELOPE ... VOUCHER, plus LEDGER/GROUP masters)
  examples/sample.pdf   Tally's "Ledger Account" print layout (normal and detailed)
plus examples/sample.entries.json, the contract form they should all read back to.

Usage: python scripts/make_sample.py [outdir]     (PDF output needs PyMuPDF)
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import random
import sys
from pathlib import Path
from xml.sax.saxutils import escape

COMPANY = "Example Traders Pvt Ltd"
ADDRESS = "Plot 0, Sample Industrial Estate, Example City"
EMAIL = "accounts@example.com"
FY_START = dt.date(2025, 4, 1)
FY_END = dt.date(2026, 3, 31)
NO_NAME = "(no name)"

# expense ledger -> Tally parent group (for the XML masters)
LEDGERS = {
    "Purchases - Trading Goods": "Purchase Accounts",
    "Freight Inward": "Direct Expenses",
    "Packing Material": "Direct Expenses",
    "Warehouse Rent": "Indirect Expenses",
    "Electricity Charges": "Indirect Expenses",
    "Generator Diesel": "Indirect Expenses",
    "AMC - Forklift": "Indirect Expenses",
    "Forklift Repairs": "Indirect Expenses",
    "Vehicle Running & Repairs": "Indirect Expenses",
    "Printing & Stationery": "Indirect Expenses",
    "Professional Fees - Audit": "Indirect Expenses",
    "Office Expenses": "Indirect Expenses",
    "Travelling Expenses": "Indirect Expenses",
    "Advertisement & Publicity": "Indirect Expenses",
    "Repairs to Building": "Indirect Expenses",
    "Computer & Office Equipment": "Office Equipment",
}
GROUPS = {"Office Equipment": "Fixed Assets"}
SUPPLIERS = ["Silverline Wholesale", "Greenleaf Distributors", "Copperfield Imports", "Pinewood Traders",
             "Northstar Agencies", "Bluebell Merchandise", "Quayside Supply Co"]


def months():
    d = FY_START
    while d <= FY_END:
        yield d.year, d.month
        d = dt.date(d.year + (d.month == 12), d.month % 12 + 1, 1)


def day(rng, y, m, lo=1, hi=28):
    return dt.date(y, m, rng.randint(lo, hi)).isoformat()


def generate(seed: int = 7) -> list[dict]:
    rng = random.Random(seed)
    led = {name: [] for name in LEDGERS}
    counters: dict[str, int] = {}

    def vno(prefix):
        counters[prefix] = counters.get(prefix, 0) + 1
        return f"{prefix}-{counters[prefix]:04d}"

    def bill(ledger, date, party, amount, vtype="Purchase", vch=None, narration=None, prefix="P"):
        e = {"date": date, "side": "Cr", "party": party, "vtype": vtype, "vch": vch or vno(prefix),
             "debit": round(amount, 2), "credit": 0.0}
        if narration:
            e["narration"] = narration
        led[ledger].append(e)
        return e

    def credit(ledger, date, party, amount, vtype="Debit Note", prefix="DN"):
        led[ledger].append({"date": date, "side": "Dr", "party": party, "vtype": vtype, "vch": vno(prefix),
                            "debit": 0.0, "credit": round(amount, 2)})

    for y, m in months():
        # trading purchases: about 24 bills a month across seven suppliers
        for _ in range(rng.randint(20, 26)):
            bill("Purchases - Trading Goods", day(rng, y, m), rng.choice(SUPPLIERS),
                 rng.randrange(18000, 95000, 5) + rng.choice([0, 0.5]))
        bill("Freight Inward", day(rng, y, m), "Bluegate Logistics", rng.randrange(9000, 16000, 50), prefix="F")
        bill("Freight Inward", day(rng, y, m), "Swiftline Carriers", rng.randrange(4000, 9000, 50), prefix="F")
        bill("Packing Material", day(rng, y, m, 1, 14), "Northwind Packaging", rng.randrange(14000, 22000, 10), prefix="PK")
        bill("Packing Material", day(rng, y, m, 15, 28), "Local Vendor", rng.randrange(1500, 4500, 10), "Journal", prefix="J")
        bill("Warehouse Rent", f"{y}-{m:02d}-05", "Harbourview Estates", 85000, "Journal", prefix="J")
        summer = 1.45 if m in (5, 6, 7, 8) else 1.0
        bill("Electricity Charges", day(rng, y, m, 8, 14), "Lumen Power Distribution",
             round(rng.uniform(52000, 60000) * summer), "Journal", prefix="J")
        # diesel: mostly one pump, in round sums
        for d in sorted(rng.sample(range(2, 27), 2)):
            bill("Generator Diesel", f"{y}-{m:02d}-{d:02d}", "Sunrise Fuel Station", rng.choice([25000, 30000]),
                 "Journal", prefix="J")
        if m % 3 == 0:
            bill("Generator Diesel", day(rng, y, m, 27, 28), "Crossroads Petroleum", rng.randrange(9000, 14000, 10),
                 "Journal", prefix="J")
        bill("AMC - Forklift", f"{y}-{m:02d}-10", "Orbit Forklift Services", 9500, "Journal", prefix="J")
        bill("Vehicle Running & Repairs", day(rng, y, m), "Riverbend Motors", rng.randrange(6000, 14000, 10), prefix="V")
        bill("Printing & Stationery", day(rng, y, m), "Maple Print House", rng.randrange(7000, 13000, 10), prefix="PS")
        bill("Travelling Expenses", day(rng, y, m), "Atlas Travel Desk", rng.randrange(9000, 16000, 10), "Journal", prefix="J")
        if m % 2 == 0:
            bill("Advertisement & Publicity", day(rng, y, m), "Brightsign Media", rng.randrange(20000, 30000, 100),
                 "Journal", prefix="J")
        # office expenses carry narration (so the PDF prints them in the detailed layout)
        for _ in range(2):
            bill("Office Expenses", day(rng, y, m), "Cash", rng.randrange(800, 3500, 10), "Payment",
                 narration=f"Being petty cash spent on office upkeep, voucher book {rng.randint(10, 99)}", prefix="PY")
        bill("Office Expenses", day(rng, y, m), "Harbor Office Supplies", rng.randrange(3000, 7000, 10),
             narration=f"Office consumables for the month of {dt.date(y, m, 1):%B %Y}", prefix="P")
        if m % 3 == 1:
            bill("Professional Fees - Audit", day(rng, y, m, 5, 25), "Kestrel & Co Chartered Accountants", 59000,
                 "Journal", prefix="J")

    # -- planted patterns --------------------------------------------------------
    pur = "Purchases - Trading Goods"
    # 1. exact duplicates (same party, date, amount, voucher number): two cases
    for i in (40, 160):
        e = dict(led[pur][i])
        led[pur].insert(i + 1, e)
    # 2. same party, day and amount on a different voucher
    bill("Packing Material", "2025-09-17", "Northwind Packaging", 18500, prefix="PK")
    bill("Packing Material", "2025-09-17", "Northwind Packaging", 18500, prefix="PK")
    # 3. a reused voucher number on two different bills
    reused = led[pur][100]["vch"]
    bill(pur, "2025-12-19", "Quayside Supply Co", 41250, vch=reused)
    # 4. a monthly spike: one large printing order in August
    bill("Printing & Stationery", "2025-08-21", "Maple Print House", 196400, prefix="PS")
    # 5. a year-end spike in a sparse ledger
    bill("Repairs to Building", "2025-06-12", "Local Vendor", 18400, "Journal", prefix="J")
    bill("Repairs to Building", "2025-11-03", "Fernhill Builders", 15200, "Journal", prefix="J")
    bill("Repairs to Building", "2026-03-27", "Fernhill Builders", 338000, "Journal", prefix="J")
    bill("Repairs to Building", "2026-03-30", "Local Vendor", 24500, "Journal", prefix="J")
    # 6. contract plus repair: four repair bills of the same value from the AMC vendor
    for d in ("2025-07-08", "2025-09-23", "2025-12-04", "2026-02-11"):
        bill("Forklift Repairs", d, "Orbit Forklift Services", 42000, "Journal", prefix="J")
    # 7. low returns: two small debit notes against about 2 crore of purchases
    credit(pur, "2025-10-14", "Greenleaf Distributors", 12600)
    credit(pur, "2026-01-22", "Pinewood Traders", 9850)
    # 8. two near-identical audit bills four days apart
    bill("Professional Fees - Audit", "2026-02-10", "Kestrel & Co Chartered Accountants", 118000, "Journal", prefix="J")
    bill("Professional Fees - Audit", "2026-02-14", "Kestrel & Co Chartered Accountants", 117500, "Journal", prefix="J")
    # 9. the same narration on bills of two different parties
    note = "Being stationery and pantry items bought for the front office"
    bill("Office Expenses", "2025-11-18", "Harbor Office Supplies", 6240, narration=note, prefix="P")
    bill("Office Expenses", "2025-11-26", "Pinewood Traders", 5980, narration=note, prefix="P")
    # 10. entries with no named party at all
    bill("Vehicle Running & Repairs", "2025-10-30", NO_NAME, 7800, "Journal", prefix="J")
    bill("Vehicle Running & Repairs", "2026-01-09", NO_NAME, 12300, "Journal", prefix="J")
    # capital purchases (kept apart from running expenses)
    bill("Computer & Office Equipment", "2025-07-15", "Crestline IT Services", 284000, prefix="P")
    bill("Computer & Office Equipment", "2026-01-28", "Crestline IT Services", 96500, prefix="P")

    out = []
    for name in LEDGERS:
        es = sorted(led[name], key=lambda e: e["date"])  # stable: planted copies stay beside their original
        net = round(sum(e["debit"] - e["credit"] for e in es), 2)
        out.append({"name": name, "opening": 0.0, "closing": abs(net) if net else None,
                    "closing_side": ("Dr" if net > 0 else "Cr") if net else None, "net": net, "entries": es})
    return out


# -- amounts and dates in Tally's print style -------------------------------------
def inr2(x: float) -> str:
    whole, frac = f"{abs(x):.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        whole = ",".join(parts + [tail])
    return whole + "." + frac


def tdate(d: str, year4=False) -> str:
    x = dt.date.fromisoformat(d)
    return f"{x.day}-{x:%b}-{x:%Y}" if year4 else f"{x.day}-{x:%b-%y}"


# -- CSV ---------------------------------------------------------------------------
def write_csv(ledgers, path, period_start=FY_START):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow([COMPANY])
    w.writerow([f"Ledger lines, {tdate(period_start.isoformat(), True)} to {tdate(FY_END.isoformat(), True)}"])
    w.writerow([])
    w.writerow(["Ledger", "Date", "Particulars", "Vch Type", "Vch No.", "Debit", "Credit", "Narration"])
    start = tdate(period_start.isoformat(), True)
    for led in ledgers:
        ob = led["opening"]
        w.writerow([led["name"], start, "Opening Balance", "", "", inr2(ob) if ob > 0 else "",
                    inr2(-ob) if ob < 0 else "", ""])
        for e in led["entries"]:
            w.writerow([led["name"], tdate(e["date"], True), "" if e["party"] == NO_NAME else e["party"], e["vtype"],
                        e["vch"], inr2(e["debit"]) if e["debit"] else "", inr2(e["credit"]) if e["credit"] else "",
                        e.get("narration", "")])
        net = led["net"]
        # Tally prints the closing balance on the opposite side
        w.writerow([led["name"], "", "Closing Balance", "", "", inr2(-net) if net < 0 else "",
                    inr2(net) if net > 0 else "", ""])
    Path(path).write_text(buf.getvalue(), encoding="utf-8")


# -- Tally XML ---------------------------------------------------------------------
def write_xml(ledgers, path, parents=None, groups=None):
    parents = parents or {}
    groups = groups or {}
    x = ['<?xml version="1.0" encoding="utf-8"?>', "<ENVELOPE>",
         " <HEADER>", "  <TALLYREQUEST>Import Data</TALLYREQUEST>", " </HEADER>",
         " <BODY>", "  <IMPORTDATA>", "   <REQUESTDESC>", "    <REPORTNAME>All Masters</REPORTNAME>",
         "    <STATICVARIABLES>", f"     <SVCURRENTCOMPANY>{escape(COMPANY)}</SVCURRENTCOMPANY>",
         "    </STATICVARIABLES>", "   </REQUESTDESC>", "   <REQUESTDATA>"]
    for g, parent in groups.items():
        x += ['    <TALLYMESSAGE xmlns:UDF="TallyUDF">', f'     <GROUP NAME="{escape(g)}" ACTION="Create">',
              f"      <PARENT>{escape(parent)}</PARENT>", "     </GROUP>", "    </TALLYMESSAGE>"]
    others = sorted({e["party"] for led in ledgers for e in led["entries"]} - {led["name"] for led in ledgers} - {NO_NAME})
    for led in ledgers:
        x += ['    <TALLYMESSAGE xmlns:UDF="TallyUDF">', f'     <LEDGER NAME="{escape(led["name"])}" ACTION="Create">',
              f'      <PARENT>{escape(parents.get(led["name"], "Indirect Expenses"))}</PARENT>',
              f'      <OPENINGBALANCE>{-led["opening"]:.2f}</OPENINGBALANCE>', "     </LEDGER>", "    </TALLYMESSAGE>"]
    for p in others:
        parent = "Cash-in-Hand" if p == "Cash" else "Sundry Creditors"
        x += ['    <TALLYMESSAGE xmlns:UDF="TallyUDF">', f'     <LEDGER NAME="{escape(p)}" ACTION="Create">',
              f"      <PARENT>{parent}</PARENT>", "      <OPENINGBALANCE>0.00</OPENINGBALANCE>", "     </LEDGER>",
              "    </TALLYMESSAGE>"]
    n = 0
    for led in ledgers:
        for e in led["entries"]:
            n += 1
            amt = e["debit"] - e["credit"]  # this ledger's line: Tally signs a debit negative
            x += ['    <TALLYMESSAGE xmlns:UDF="TallyUDF">',
                  f'     <VOUCHER REMOTEID="sample-{n:05d}" VCHTYPE="{escape(e["vtype"])}" ACTION="Create" '
                  'OBJVIEW="Accounting Voucher View">',
                  f'      <DATE>{e["date"].replace("-", "")}</DATE>',
                  f'      <VOUCHERTYPENAME>{escape(e["vtype"])}</VOUCHERTYPENAME>',
                  f'      <VOUCHERNUMBER>{escape(e["vch"])}</VOUCHERNUMBER>']
            if e["party"] != NO_NAME:
                x.append(f'      <PARTYLEDGERNAME>{escape(e["party"])}</PARTYLEDGERNAME>')
            if e.get("narration"):
                x.append(f'      <NARRATION>{escape(e["narration"])}</NARRATION>')
            x += ["      <ISCANCELLED>No</ISCANCELLED>", "      <ISOPTIONAL>No</ISOPTIONAL>"]
            lines = [(led["name"], -amt)]
            if e["party"] != NO_NAME:
                lines.append((e["party"], amt))
            for name, a in lines:
                x += ["      <ALLLEDGERENTRIES.LIST>", f"       <LEDGERNAME>{escape(name)}</LEDGERNAME>",
                      f"       <ISDEEMEDPOSITIVE>{'Yes' if a < 0 else 'No'}</ISDEEMEDPOSITIVE>",
                      f"       <AMOUNT>{a:.2f}</AMOUNT>", "      </ALLLEDGERENTRIES.LIST>"]
            x += ["     </VOUCHER>", "    </TALLYMESSAGE>"]
    x += ["   </REQUESTDATA>", "  </IMPORTDATA>", " </BODY>", "</ENVELOPE>", ""]
    Path(path).write_text("\n".join(x), encoding="utf-8")


# -- PDF in Tally's "Ledger Account" print layout -----------------------------------
NORMAL = {"date_r": 95, "marker": 102, "party": 119, "party_w": 110, "vtype": 237, "vch": 392}
DETAILED = {"date_r": 82, "marker": 88, "party": 99, "party_w": 200, "vtype": 305, "vch": 405, "narr": 150,
            "narr_w": 270}
DEBIT_R, CREDIT_R, FS = 485, 567, 8.7
TOP, BOTTOM = 188, 740


def write_pdf(ledgers, path, period=(FY_START, FY_END)):
    import pymupdf

    doc = pymupdf.open()
    width = lambda t, font="helv", fs=FS: pymupdf.get_text_length(t, fontname=font, fontsize=fs)
    per = f"{tdate(period[0].isoformat())} to {tdate(period[1].isoformat())}"

    def text(pg, x, y, t, font="helv", fs=FS):
        pg.insert_text((x, y), t, fontname=font, fontsize=fs)

    def right(pg, xr, y, t, font="helv", fs=FS):
        text(pg, xr - width(t, font, fs), y, t, font, fs)

    def centre(pg, y, t, font="helv", fs=FS):
        text(pg, (595 - width(t, font, fs)) / 2, y, t, font, fs)

    def wrap(t, w, font="helv"):
        lines, cur = [], ""
        for word in t.split():
            nxt = (cur + " " + word).strip()
            if cur and width(nxt, font) > w:
                lines.append(cur)
                cur = word
            else:
                cur = nxt
        return lines + ([cur] if cur else [])

    pno = 0
    for led in ledgers:
        detailed = any(e.get("narration") for e in led["entries"])
        L = DETAILED if detailed else NORMAL
        dsum = csum = 0.0

        def header(first, led=led, detailed=detailed, L=L):
            nonlocal pno
            pno += 1
            pg = doc.new_page(width=595, height=841)
            if first:
                centre(pg, 45, COMPANY, "hebo", 11.6)
                centre(pg, 61, ADDRESS)
                text(pg, 220, 77, f"E-Mail : {EMAIL}")
                centre(pg, 98, led["name"], "hebo", 9.6)
                centre(pg, 113, "Ledger Account", "hebo", 9.6)
                centre(pg, 144, per)
                y0 = 175
            else:
                text(pg, 39, 44, led["name"], "hebo")
                text(pg, 39, 57, f"Ledger Account : {per}")
                y0 = 79
            text(pg, 546, y0 - 13, f"Page {pno}")
            text(pg, 40 if detailed else 62, y0, "Date", "hebo")
            text(pg, L["party"] - 7 if not detailed else L["party"], y0, "Particulars", "hebo")
            text(pg, L["vtype"], y0, "Vch Type", "hebo")
            text(pg, 370, y0, "Vch No.", "hebo")
            text(pg, 466, y0, "Debit", "hebo")
            text(pg, 546, y0, "Credit", "hebo")
            pg.draw_line((36, y0 + 5), (575, y0 + 5), width=0.5)
            return pg, y0 + 22

        pg, y = header(True)
        if led["opening"]:
            o = led["opening"]
            text(pg, L["marker"], y, "Dr" if o > 0 else "Cr")
            text(pg, L["party"], y, "Opening Balance", "hebo")
            right(pg, DEBIT_R if o > 0 else CREDIT_R, y, inr2(abs(o)), "hebo")
            dsum += max(o, 0)
            csum += max(-o, 0)
            y += 15
        for e in led["entries"]:
            party = "" if e["party"] == NO_NAME else e["party"]
            plines = wrap(party, L["party_w"]) if not detailed else [party]
            nlines = wrap(e["narration"], L["narr_w"]) if detailed and e.get("narration") else []
            need = 15 + 11 * (len(plines) - 1 if plines else 0) + 11 * len(nlines)
            if y + need > BOTTOM:
                text(pg, 129, 769, "Carried Over", "hebo")
                right(pg, DEBIT_R, 769, inr2(dsum), "hebo")
                right(pg, CREDIT_R, 769, inr2(csum), "hebo")
                text(pg, 515, 792, "continued ...")
                pg, y = header(False)
                text(pg, 129, y - 6, "Brought Forward", "hebo")
                right(pg, DEBIT_R, y - 6, inr2(dsum), "hebo")
                right(pg, CREDIT_R, y - 6, inr2(csum), "hebo")
                y += 12
            right(pg, L["date_r"], y, tdate(e["date"]))
            text(pg, L["marker"], y, e["side"])
            for k, pl in enumerate(plines):
                text(pg, L["party"], y + 11 * k, pl)
            text(pg, L["vtype"], y, e["vtype"])
            if e["vch"]:
                text(pg, L["vch"], y, e["vch"])
            if e["debit"]:
                right(pg, DEBIT_R, y, inr2(e["debit"]))
            elif e["credit"]:
                right(pg, CREDIT_R, y, inr2(e["credit"]))
            yy = y + 11 * max(len(plines), 1)
            for nl in nlines:
                text(pg, L["narr"], yy, nl)
                yy += 11
            dsum += e["debit"]
            csum += e["credit"]
            y = yy + 4
        if y + 45 > 760:
            text(pg, 129, 769, "Carried Over", "hebo")
            right(pg, DEBIT_R, 769, inr2(dsum), "hebo")
            right(pg, CREDIT_R, 769, inr2(csum), "hebo")
            pg, y = header(False)
            text(pg, 129, y - 6, "Brought Forward", "hebo")
            right(pg, DEBIT_R, y - 6, inr2(dsum), "hebo")
            right(pg, CREDIT_R, y - 6, inr2(csum), "hebo")
            y += 12
        pg.draw_line((430, y + 1), (575, y + 1), width=0.5)
        y += 12
        right(pg, DEBIT_R, y, inr2(dsum), "hebo")
        right(pg, CREDIT_R, y, inr2(csum), "hebo")
        net = round(dsum - csum, 2)
        if net:
            y += 13
            text(pg, 88 if not detailed else 60, y, "Dr" if net > 0 else "Cr", "hebo")
            text(pg, 129, y, "Closing Balance", "hebo")
            # printed on the opposite side so that both columns total the same
            right(pg, CREDIT_R if net > 0 else DEBIT_R, y, inr2(abs(net)), "hebo")
            y += 13
            total = max(dsum, csum)
            right(pg, DEBIT_R, y, inr2(total), "hebo")
            right(pg, CREDIT_R, y, inr2(total), "hebo")
    doc.set_metadata({"title": f"{COMPANY} - ledger accounts (synthetic sample)", "author": "", "creator": "",
                      "producer": "", "creationDate": "", "modDate": ""})
    doc.save(str(path), garbage=4, deflate=True, no_new_id=True)


def main(outdir="examples", seed=7):
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    ledgers = generate(seed)
    (out / "sample.entries.json").write_text(json.dumps(ledgers, indent=1) + "\n", encoding="utf-8")
    write_csv(ledgers, out / "sample.csv")
    write_xml(ledgers, out / "sample.xml", LEDGERS, GROUPS)
    write_pdf(ledgers, out / "sample.pdf")
    n = sum(len(led["entries"]) for led in ledgers)
    print(f"wrote {out}/sample.{{entries.json,csv,xml,pdf}}: {len(ledgers)} ledgers, {n} entries")


if __name__ == "__main__":
    main(*(sys.argv[1:2] or []))
