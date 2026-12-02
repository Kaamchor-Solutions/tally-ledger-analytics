import json
import re

import pytest

from tally_ledger_analytics.cli import main

ROOT = __import__("pathlib").Path(__file__).resolve().parent.parent


def flag_set(path):
    data = json.loads(path.read_text())
    return sorted((f["rule"], f["sev"], f["title"], f["amount"], f["n"]) for f in data["flags"])


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    out = {}
    for ext in ("csv", "xml", "pdf"):
        if ext == "pdf":
            pytest.importorskip("pymupdf")
        d = tmp_path_factory.mktemp(ext)
        rc = main(["run", str(ROOT / "examples" / f"sample.{ext}"), "-c", str(ROOT / "config.yaml"),
                   "--out-dir", str(d), "--keep-json", "--strict"])
        assert rc == 0
        out[ext] = d
    return out


def test_run_gives_the_same_flags_for_every_format(runs):
    sets = {ext: flag_set(d / "sample.data.json") for ext, d in runs.items()}
    assert sets["csv"] == sets["xml"] == sets["pdf"]
    assert len(sets["csv"]) == 13


def test_run_writes_one_offline_html(runs):
    html = (runs["csv"] / "sample.dashboard.html").read_text()
    assert "/*__DATA__*/" not in html and "__TITLE__" not in html
    assert "<title>Example Traders Pvt Ltd - Expense check 2025-26</title>" in html
    # offline: no external scripts, styles or fetches
    assert not re.search(r'<(script|link)[^>]+(src|href)="https?:', html)
    assert "fetch(" not in html


def test_ingest_analyze_report_chain(tmp_path):
    e, d, h = tmp_path / "e.json", tmp_path / "d.json", tmp_path / "d.html"
    assert main(["ingest", str(ROOT / "examples" / "sample.xml"), "-o", str(e), "-q"]) == 0
    assert main(["analyze", str(e), "-o", str(d), "-c", str(ROOT / "config.yaml")]) == 0
    assert main(["report", str(d), "-o", str(h)]) == 0
    assert json.loads(d.read_text())["meta"]["storage_key"] == "tla-volume-example-traders-pvt-ltd-2025-26"
    assert h.stat().st_size > 50_000


def test_bad_input_exits_2(tmp_path):
    p = tmp_path / "bad.json"
    p.write_text("[{}]")
    assert main(["analyze", str(p), "-o", str(tmp_path / "x.json")]) == 2


def test_committed_dashboard_is_current(runs):
    """examples/dashboard.html is built from examples/sample.pdf; rebuild it when this fails."""
    built = (runs["pdf"] / "sample.dashboard.html").read_text()
    assert built == (ROOT / "examples" / "dashboard.html").read_text()
