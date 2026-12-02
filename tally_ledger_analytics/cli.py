"""Command line: tla ingest | analyze | report | run."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__, contract, report
from .analyze import analyze
from .config import load_config
from .ingest import read


def _cfg(path):
    if path is None and Path("config.yaml").exists():
        path = "config.yaml"
    return load_config(path)


def _check(ledgers, quiet=False) -> int:
    bad = 0
    for name, net, exp, ok in contract.balance_check(ledgers):
        bad += not ok
        if not ok or not quiet:
            print(f"{'OK ' if ok else 'BAD'} net={net:>15,.2f} closing={exp:>15,.2f}  {name}", file=sys.stderr)
    n = sum(len(led["entries"]) for led in ledgers)
    print(f"ledgers {len(ledgers)}  entries {n}  balance mismatches {bad}", file=sys.stderr)
    return bad


def cmd_ingest(a) -> int:
    cfg = _cfg(a.config)
    ledgers = read(a.input, cfg)
    bad = _check(ledgers, a.quiet)
    contract.dump(ledgers, a.output)
    print(f"wrote {a.output}", file=sys.stderr)
    return 1 if bad and a.strict else 0


def cmd_analyze(a) -> int:
    cfg = _cfg(a.config)
    ledgers = contract.load(a.input)
    data = analyze(ledgers, cfg, source=a.source)
    Path(a.output).write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    _summary(data)
    print(f"wrote {a.output}", file=sys.stderr)
    return 0


def cmd_report(a) -> int:
    data = json.loads(Path(a.input).read_text(encoding="utf-8"))
    out = report.write(data, a.output)
    print(f"wrote {out} ({out.stat().st_size:,} bytes)", file=sys.stderr)
    return 0


def cmd_run(a) -> int:
    cfg = _cfg(a.config)
    src = Path(a.input)
    ledgers = read(src, cfg)
    bad = _check(ledgers, quiet=True)
    if bad and a.strict:
        return 1
    fmt = {".pdf": "PDF", ".xml": "XML", ".csv": "CSV", ".xlsx": "Excel"}.get(src.suffix.lower(), src.suffix)
    data = analyze(ledgers, cfg, source=f"Tally ledger export ({fmt}), {len(ledgers)} ledgers")
    _summary(data)
    outdir = Path(a.out_dir) if a.out_dir else src.parent
    stem = src.stem
    outdir.mkdir(parents=True, exist_ok=True)
    if a.keep_json:
        contract.dump(ledgers, outdir / f"{stem}.entries.json")
        (outdir / f"{stem}.data.json").write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False))
    out = report.write(data, a.output or outdir / f"{stem}.dashboard.html")
    print(f"wrote {out}", file=sys.stderr)
    return 0


def _summary(data) -> None:
    m = data["meta"]
    print(f"records {m['entries']}  running {m['running']:,}  capital {m['capital']:,}  flags {len(data['flags'])}",
          file=sys.stderr)
    for f in data["flags"]:
        print(f"  {f['sev']:<6} {f['cat']:<18} {f['title']}", file=sys.stderr)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="tla", description="Tally ledger exports in, flagged expense dashboard out.")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("ingest", help="read a PDF, CSV, XLSX or Tally XML export into ledger entries JSON")
    s.add_argument("input")
    s.add_argument("-o", "--output", required=True)
    s.add_argument("-c", "--config")
    s.add_argument("-q", "--quiet", action="store_true", help="print only ledgers that fail the balance check")
    s.add_argument("--strict", action="store_true", help="exit 1 when any ledger fails the balance check")
    s.set_defaults(fn=cmd_ingest)

    s = sub.add_parser("analyze", help="ledger entries JSON -> dashboard data JSON with flags")
    s.add_argument("input")
    s.add_argument("-o", "--output", required=True)
    s.add_argument("-c", "--config")
    s.add_argument("--source", help="text for the 'source' line of the report")
    s.set_defaults(fn=cmd_analyze)

    s = sub.add_parser("report", help="dashboard data JSON -> one offline HTML file")
    s.add_argument("input")
    s.add_argument("-o", "--output", required=True)
    s.set_defaults(fn=cmd_report)

    s = sub.add_parser("run", help="ingest + analyze + report in one step")
    s.add_argument("input")
    s.add_argument("-c", "--config")
    s.add_argument("-o", "--output", help="HTML path (default: <input>.dashboard.html beside the input)")
    s.add_argument("--out-dir")
    s.add_argument("--keep-json", action="store_true", help="also write the entries and data JSON")
    s.add_argument("--strict", action="store_true", help="stop when any ledger fails the balance check")
    s.set_defaults(fn=cmd_run)

    a = p.parse_args(argv)
    try:
        return a.fn(a)
    except (ValueError, contract.ContractError, FileNotFoundError) as e:
        print(f"tla: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
