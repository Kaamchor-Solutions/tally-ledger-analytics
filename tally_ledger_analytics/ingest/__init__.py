"""Readers. Each turns one export format into the ledger_entries contract."""
from __future__ import annotations

from pathlib import Path

from ..contract import finish, validate


def read(path: str | Path, cfg: dict) -> list[dict]:
    """Pick a reader by file extension, read, compute ``net``, and validate."""
    p = Path(path)
    ext = p.suffix.lower()
    ing = cfg.get("ingest", {})
    if ext == ".pdf":
        from .pdf import read_pdf

        ledgers = read_pdf(p, ing.get("pdf") or {})
    elif ext in (".csv", ".tsv", ".txt"):
        from .tabular import read_csv

        ledgers = read_csv(p, ing.get("csv") or {})
    elif ext in (".xlsx", ".xlsm"):
        from .tabular import read_xlsx

        ledgers = read_xlsx(p, ing.get("csv") or {})
    elif ext == ".xml":
        from .tally_xml import read_xml

        ledgers = read_xml(p, ing, cfg.get("party_ledgers") or {})
    else:
        raise ValueError(f"{p.name}: unknown format {ext!r}; expected .pdf, .csv, .xlsx or .xml")
    finish(ledgers)
    validate(ledgers)
    return ledgers
