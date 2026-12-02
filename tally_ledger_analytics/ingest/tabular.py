"""Reader for ledger or day-book exports saved as CSV (standard library) or Excel (.xlsx, needs openpyxl).

Expected shape: one row per ledger line, with a header row. Rows above the header
(company name, period) are skipped: the header is the first row that names a date
column and a debit, credit or amount column. Column names are matched
case-insensitively against ``DEFAULT_COLUMNS``; override them in config.yaml under
``ingest.csv.columns``. Example (the layout of ``examples/sample.csv``)::

    Ledger,Date,Particulars,Vch Type,Vch No.,Debit,Credit,Narration
    Freight Inward,2025-04-01,Opening Balance,,,0.00,,
    Freight Inward,2025-04-03,Bluegate Logistics,Purchase,F-101,"12,400.00",,

- With no ledger column (a single-ledger export), set ``ingest.csv.ledger``.
- A signed ``Amount`` column (debit positive) can replace Debit/Credit; with a
  ``Dr/Cr`` column beside it, the amount is unsigned and the column gives the side.
- Rows whose Particulars start with "Opening Balance" / "Closing Balance" set the
  balances; "Total", "Grand Total", "Carried Over" and "Brought Forward" rows are skipped.
- A row with no date takes the date of the row above (Tally prints a date once per day).
"""
from __future__ import annotations

import csv
import datetime as dt
import re
from pathlib import Path

from ..contract import NO_NAME

DEFAULT_COLUMNS = {
    "ledger": ["Ledger", "Ledger Name", "Account"],
    "date": ["Date", "Voucher Date"],
    "party": ["Particulars", "Party", "Party Name"],
    "vtype": ["Vch Type", "Voucher Type", "Type"],
    "vch": ["Vch No.", "Vch No", "Voucher No.", "Voucher No", "Voucher Number"],
    "debit": ["Debit", "Debit Amount", "Dr Amount"],
    "credit": ["Credit", "Credit Amount", "Cr Amount"],
    "amount": ["Amount"],
    "side": ["Dr/Cr", "Side"],
    "narration": ["Narration"],
}
DATE_FORMATS = ["%Y-%m-%d", "%d-%b-%y", "%d-%b-%Y", "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%d-%m-%y", "%d/%m/%y"]
SKIP = ("total", "grand total", "carried over", "brought forward")


def parse_amount(v) -> float:
    if v is None:
        return 0.0
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if not s or s == "-":
        return 0.0
    neg = s.startswith("(") and s.endswith(")")
    s = re.sub(r"(?i)\b(dr|cr)\b\.?", "", s)
    s = re.sub(r"[^\d.\-]", "", s)
    if not s:
        return 0.0
    x = float(s)
    return -x if neg else x


def parse_date(v, formats) -> str | None:
    if v is None or v == "":
        return None
    if isinstance(v, dt.datetime):
        return v.date().isoformat()
    if isinstance(v, dt.date):
        return v.isoformat()
    s = str(v).strip()
    for f in formats:
        try:
            return dt.datetime.strptime(s, f).date().isoformat()
        except ValueError:
            pass
    raise ValueError(f"cannot read date {s!r}; add its format to ingest.csv.date_formats")


def _find_header(rows: list[list], cols: dict) -> tuple[int, dict]:
    want = {k: [c.casefold() for c in (v if isinstance(v, list) else [v])] for k, v in cols.items() if v}
    for i, row in enumerate(rows[:50]):
        cells = [str(c).strip().casefold() if c is not None else "" for c in row]
        idx = {}
        for k, names in want.items():
            for n in names:
                if n in cells:
                    idx[k] = cells.index(n)
                    break
        if "date" in idx and ("debit" in idx or "credit" in idx or "amount" in idx):
            return i, idx
    raise ValueError("no header row found: need a Date column and a Debit, Credit or Amount column "
                     "(set ingest.csv.columns in config.yaml)")


def rows_to_ledgers(rows: list[list], opts: dict) -> list[dict]:
    cols = {**DEFAULT_COLUMNS, **(opts.get("columns") or {})}
    formats = opts.get("date_formats") or DATE_FORMATS
    fixed_ledger = opts.get("ledger")
    h, idx = _find_header(rows, cols)
    ledgers: dict[str, dict] = {}
    last_date: dict[str, str] = {}
    closing_seen: set[str] = set()

    def cell(row, k):
        i = idx.get(k)
        if i is None or i >= len(row):
            return None
        v = row[i]
        return v.strip() if isinstance(v, str) else v

    for n, row in enumerate(rows[h + 1:], start=h + 2):
        if not any(c not in (None, "") for c in row):
            continue
        name = fixed_ledger or cell(row, "ledger")
        if not name:
            raise ValueError(f"row {n}: no ledger name (add a Ledger column or set ingest.csv.ledger)")
        name = str(name)
        led = ledgers.setdefault(name, {"name": name, "opening": 0.0, "closing": None, "closing_side": None,
                                        "entries": []})
        party = str(cell(row, "party") or "").strip()
        low = party.casefold()
        if "amount" in idx and cell(row, "amount") not in (None, ""):
            a = parse_amount(cell(row, "amount"))
            sd = str(cell(row, "side") or "").strip().title()
            if sd in ("Dr", "Cr"):
                a = abs(a) if sd == "Dr" else -abs(a)
            debit, credit = (a, 0.0) if a >= 0 else (0.0, -a)
        else:
            debit, credit = parse_amount(cell(row, "debit")), parse_amount(cell(row, "credit"))
        if low.startswith("opening balance"):
            led["opening"] = round(debit - credit, 2)
            continue
        if low.startswith("closing balance"):
            bal = round(debit - credit, 2)
            # Tally prints the closing amount on the opposite side, to balance the account
            led["closing"], led["closing_side"] = (abs(bal), "Cr" if bal > 0 else "Dr") if bal else (None, None)
            closing_seen.add(name)
            continue
        if low in SKIP or str(cell(row, "date") or "").casefold() in SKIP:
            continue
        date = parse_date(cell(row, "date"), formats) or last_date.get(name)
        if date is None:
            raise ValueError(f"row {n}: entry with no date")
        last_date[name] = date
        e = {"date": date, "side": "Cr" if debit > 0 else "Dr", "party": party or NO_NAME,
             "vtype": str(cell(row, "vtype") or ""), "vch": str(cell(row, "vch") or ""),
             "debit": round(debit, 2), "credit": round(credit, 2)}
        narr = cell(row, "narration")
        if narr:
            e["narration"] = str(narr)
        led["entries"].append(e)
    out = list(ledgers.values())
    for led in out:
        if led["name"] not in closing_seen:
            # no closing line in the export: take it from the entries (the balance check then proves nothing)
            net = round(led["opening"] + sum(e["debit"] - e["credit"] for e in led["entries"]), 2)
            led["closing"], led["closing_side"] = (abs(net), "Dr" if net > 0 else "Cr") if net else (None, None)
    return out


def _sniff(text: str) -> str:
    """The delimiter that splits the most lines into the same number of cells (title rows above the header vary)."""
    lines = [ln for ln in text.splitlines() if ln.strip()][:200]
    best, score = ",", -1
    for d in (",", ";", "\t", "|"):
        counts = [len(r) for r in csv.reader(lines, delimiter=d)]
        if not counts or max(counts) < 2:
            continue
        common = max(set(counts), key=counts.count)
        s = counts.count(common) * (common > 1)
        if s > score:
            best, score = d, s
    return best


def read_csv(path: str | Path, opts: dict | None = None) -> list[dict]:
    opts = opts or {}
    text = Path(path).read_text(encoding=opts.get("encoding", "utf-8-sig"))
    delim = opts.get("delimiter") or _sniff(text)
    rows = list(csv.reader(text.splitlines(), delimiter=delim))
    return rows_to_ledgers(rows, opts)


def read_xlsx(path: str | Path, opts: dict | None = None) -> list[dict]:
    opts = opts or {}
    try:
        import openpyxl
    except ImportError as e:  # pragma: no cover
        raise SystemExit("The Excel reader needs openpyxl: pip install 'tally-ledger-analytics[excel]'") from e
    wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
    ws = wb[opts["sheet"]] if opts.get("sheet") else wb.worksheets[0]
    rows = [list(r) for r in ws.iter_rows(values_only=True)]
    return rows_to_ledgers(rows, opts)
