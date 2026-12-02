"""Build the one-file offline dashboard: inline the analysis JSON into the template."""
from __future__ import annotations

import html
import json
from importlib import resources
from pathlib import Path

MARK = "/*__DATA__*/null"


def template() -> str:
    return resources.files(__package__).joinpath("template.html").read_text(encoding="utf-8")


def render(data: dict) -> str:
    tpl = template()
    assert MARK in tpl and "__TITLE__" in tpl
    payload = json.dumps(data, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/")
    title = html.escape(f"{data['meta']['organisation']} - Expense check {data['meta']['fy']}")
    return tpl.replace("__TITLE__", title, 1).replace(MARK, payload, 1)


def write(data: dict, out: str | Path) -> Path:
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(data), encoding="utf-8")
    return out
