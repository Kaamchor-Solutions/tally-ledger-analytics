"""The ledger_entries.json contract: load, validate, finish, balance-check.

Every reader emits this shape; the analysis step reads only this shape. The JSON
Schema in ``schema/ledger-entries.schema.json`` is the published form. Validation
uses ``jsonschema`` when it is installed and a small hand validator otherwise; both
enforce the same rules.
"""
from __future__ import annotations

import json
import re
from importlib import resources
from pathlib import Path
from typing import Any

DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
LEDGER_KEYS = {"name", "opening", "closing", "closing_side", "net", "entries", "pages"}
LEDGER_REQUIRED = {"name", "opening", "closing", "closing_side", "net", "entries"}
ENTRY_KEYS = {"date", "side", "party", "vtype", "vch", "debit", "credit", "narration", "page"}
ENTRY_REQUIRED = {"date", "side", "party", "vtype", "vch", "debit", "credit"}
NO_NAME = "(no name)"


class ContractError(ValueError):
    pass


def schema() -> dict:
    """The published JSON Schema (bundled in the wheel, or read from the source tree)."""
    try:
        return json.loads(resources.files(__package__).joinpath("ledger-entries.schema.json").read_text())
    except (FileNotFoundError, OSError):
        return json.loads((Path(__file__).resolve().parent.parent / "schema" / "ledger-entries.schema.json").read_text())


def _num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def hand_validate(data: Any) -> list[str]:
    """Return a list of problems; empty means valid."""
    errs: list[str] = []
    if not isinstance(data, list):
        return ["top level must be a list of ledgers"]
    for i, led in enumerate(data):
        at = f"[{i}]"
        if not isinstance(led, dict):
            errs.append(f"{at} must be an object")
            continue
        for k in LEDGER_REQUIRED - led.keys():
            errs.append(f"{at} missing '{k}'")
        for k in led.keys() - LEDGER_KEYS:
            errs.append(f"{at} unknown key '{k}'")
        if "name" in led and not (isinstance(led["name"], str) and led["name"]):
            errs.append(f"{at}.name must be a non-empty string")
        for k in ("opening", "net"):
            if k in led and not _num(led[k]):
                errs.append(f"{at}.{k} must be a number")
        if "closing" in led and led["closing"] is not None and not _num(led["closing"]):
            errs.append(f"{at}.closing must be a number or null")
        if "closing_side" in led and led["closing_side"] not in ("Dr", "Cr", None):
            errs.append(f"{at}.closing_side must be Dr, Cr or null")
        for j, e in enumerate(led.get("entries") if isinstance(led.get("entries"), list) else []):
            ea = f"{at}.entries[{j}]"
            if not isinstance(e, dict):
                errs.append(f"{ea} must be an object")
                continue
            for k in ENTRY_REQUIRED - e.keys():
                errs.append(f"{ea} missing '{k}'")
            for k in e.keys() - ENTRY_KEYS:
                errs.append(f"{ea} unknown key '{k}'")
            if "date" in e and not (isinstance(e["date"], str) and DATE.match(e["date"])):
                errs.append(f"{ea}.date must be YYYY-MM-DD")
            if "side" in e and e["side"] not in ("Dr", "Cr"):
                errs.append(f"{ea}.side must be Dr or Cr")
            for k in ("party", "vtype", "vch", "narration"):
                if k in e and not isinstance(e[k], str):
                    errs.append(f"{ea}.{k} must be a string")
            for k in ("debit", "credit"):
                if k in e and not (_num(e[k]) and e[k] >= 0):
                    errs.append(f"{ea}.{k} must be a number >= 0")
            if "page" in e and not (isinstance(e["page"], int) and e["page"] >= 1):
                errs.append(f"{ea}.page must be an integer >= 1")
        if "entries" in led and not isinstance(led["entries"], list):
            errs.append(f"{at}.entries must be a list")
    return errs


def validate(data: Any) -> None:
    """Raise ContractError if ``data`` does not follow the contract."""
    try:
        import jsonschema  # optional
    except ImportError:
        jsonschema = None
    if jsonschema is not None:
        v = jsonschema.Draft202012Validator(schema())
        errs = [f"{'/'.join(map(str, e.path)) or '<root>'}: {e.message}" for e in v.iter_errors(data)]
    else:
        errs = hand_validate(data)
    if errs:
        more = f" (and {len(errs) - 10} more)" if len(errs) > 10 else ""
        raise ContractError("ledger entries do not follow the contract:\n  " + "\n  ".join(errs[:10]) + more)


def finish(ledgers: list[dict]) -> list[dict]:
    """Compute ``net`` for each ledger (opening + debits - credits), rounded to paise."""
    for led in ledgers:
        led["net"] = round(led.get("opening", 0.0) + sum(e["debit"] - e["credit"] for e in led["entries"]), 2)
    return ledgers


def expected_closing(led: dict) -> float:
    """Closing balance as a signed number (debit positive). No closing line means zero."""
    if led.get("closing") is None:
        return 0.0
    return led["closing"] if led.get("closing_side") == "Dr" else -led["closing"]


def balance_check(ledgers: list[dict]) -> list[tuple[str, float, float, bool]]:
    """(name, net, expected, ok) per ledger: do the read entries add up to the closing balance?"""
    out = []
    for led in ledgers:
        exp = expected_closing(led)
        out.append((led["name"], led["net"], exp, abs(led["net"] - exp) < 0.01))
    return out


def load(path: str | Path) -> list[dict]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    validate(data)
    return data


def dump(ledgers: list[dict], path: str | Path) -> None:
    validate(ledgers)
    Path(path).write_text(json.dumps(ledgers, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
