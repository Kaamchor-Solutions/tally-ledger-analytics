"""Ledger entries -> dashboard data: spend records, groups, monthly totals, flags."""
from __future__ import annotations

import collections
import datetime as dt
import re
import statistics
from dataclasses import dataclass, field

from .config import group_of, match_any
from .contract import NO_NAME, balance_check
from .fmt import Money, dlong, month_name
from .rules import run_rules


def financial_months(dates: list[str], start_month: int) -> list[str]:
    """Every month of the financial year(s) the dates fall in, in order (YYYY-MM)."""
    if not dates:
        raise ValueError("no entries to analyse")

    def fy_start(d: dt.date) -> dt.date:
        y = d.year if d.month >= start_month else d.year - 1
        return dt.date(y, start_month, 1)

    first = fy_start(dt.date.fromisoformat(min(dates)))
    last = fy_start(dt.date.fromisoformat(max(dates)))
    out = []
    for y in range(first.year, last.year + 1):
        for k in range(12):
            m = (start_month - 1 + k) % 12 + 1
            out.append(f"{y + (start_month - 1 + k) // 12}-{m:02d}")
    return out


def slug(s: str) -> str:
    return re.sub(r"-+", "-", "".join(c if c.isalnum() else "-" for c in s.lower())).strip("-")


def fy_label(months: list[str]) -> str:
    a, b = months[0][:4], months[-1][:4]
    return a if a == b else f"{a}-{b[2:]}"


def build_records(ledgers: list[dict], cfg: dict) -> list[dict]:
    """One spend record per entry. Creditor (party) ledgers named in config contribute their bills only."""
    party_ledgers = cfg["party_ledgers"] or {}
    bill_types = set(cfg["party_ledger_bill_vtypes"])
    recs = []
    for led in ledgers:
        name = led["name"].replace("’", "'")
        for e in led["entries"]:
            if led["name"] in party_ledgers:
                if not (e["credit"] and e["vtype"] in bill_types):
                    continue  # payments to the party are not the expense
                lname, party, amt = party_ledgers[led["name"]], led["name"], e["credit"]
            else:
                lname, party, amt = name, e["party"] or NO_NAME, e["debit"] - e["credit"]
            recs.append({"led": lname, "party": party, "amt": round(amt, 2), "date": e["date"], "vch": e["vch"],
                         "vtype": e["vtype"], "page": e.get("page"), "narr": e.get("narration", "")})
    # stable sort: book order is kept within a ledger and day
    recs.sort(key=lambda r: (r["led"], r["date"]))
    for i, r in enumerate(recs):
        r["i"] = i
    return recs


@dataclass
class Context:
    recs: list[dict]
    months: list[str]
    cfg: dict
    money: Money
    by_led: dict = field(default_factory=dict)
    monthly: dict = field(default_factory=dict)
    total: dict = field(default_factory=dict)
    group: dict = field(default_factory=dict)
    capital: set = field(default_factory=set)
    flags: list = field(default_factory=list)

    def __post_init__(self):
        by = collections.defaultdict(list)
        for r in self.recs:
            by[r["led"]].append(r)
        self.by_led = dict(by)
        idx = {m: i for i, m in enumerate(self.months)}
        for led, rs in self.by_led.items():
            v = [0.0] * len(self.months)
            for r in rs:
                v[idx[r["date"][:7]]] += r["amt"]
            self.monthly[led] = [round(x, 2) for x in v]
            self.total[led] = round(sum(r["amt"] for r in rs), 2)
            self.group[led] = group_of(led, self.cfg)
        self.capital = {led for led, g in self.group.items() if g in set(self.cfg["capital_groups"])}

    @property
    def th(self) -> dict:
        return self.cfg["thresholds"]

    def placeholder(self, party: str) -> bool:
        return not party or party == NO_NAME or party in set(self.cfg["placeholder_parties"])

    def ledgers_matching(self, pattern: str) -> list[str]:
        return [led for led in self.by_led if match_any(led, [pattern])]

    def flag(self, rule, sev, cat, title, amount, what, why, ask, led=None, rs=()):
        cap = self.th.get("max_flag_entries", 200)
        self.flags.append({"rule": rule, "sev": sev, "cat": cat, "title": title, "amount": round(amount),
                           "what": what, "why": why, "ask": ask, "led": led, "rec": [r["i"] for r in list(rs)[:cap]],
                           "n": len(rs)})


def story(ctx: Context) -> list[str]:
    """Short, data-driven observations for the summary tab."""
    m, out = ctx.money, []
    running = {k: v for k, v in ctx.total.items() if k not in ctx.capital}
    rt = sum(running.values())
    if not rt:
        return out
    groups = collections.Counter()
    for led, v in running.items():
        groups[ctx.group[led]] += v
    (g1, v1), *rest = groups.most_common() or [("", 0)]
    out.append(f"The largest group is {g1}: {m.short(v1)}, {round(v1 / rt * 100)}% of running expenses."
               + (f" Next is {rest[0][0]} ({m.short(rest[0][1])})." if rest else ""))
    top = max(running, key=running.get)
    vendors = {r["party"] for r in ctx.by_led[top]}
    out.append(f"The largest ledger is {top}: {m.short(running[top])} in {len(ctx.by_led[top])} entries "
               f"from {len(vendors)} {'party' if len(vendors) == 1 else 'parties'}.")
    mt = [sum(ctx.monthly[k][i] for k in running) for i in range(len(ctx.months))]
    hi, lo = mt.index(max(mt)), mt.index(min(mt))
    out.append(f"The highest month is {month_name(ctx.months[hi])} ({m.short(mt[hi])}) and the lowest is "
               f"{month_name(ctx.months[lo])} ({m.short(mt[lo])}). The usual month is "
               f"{m.short(statistics.median(mt))}.")
    party = collections.Counter()
    for r in ctx.recs:
        if r["led"] in running and not ctx.placeholder(r["party"]):
            party[r["party"]] += r["amt"]
    if party:
        top5 = sum(v for _, v in party.most_common(5))
        out.append(f"{len(party)} named parties appear. The five largest receive {m.short(top5)}, "
                   f"{round(top5 / rt * 100)}% of running expenses.")
    ph = sum(r["amt"] for r in ctx.recs if r["led"] in running and ctx.placeholder(r["party"]))
    out.append(f"Entries with no named party add up to {m.short(ph)} ({ph / rt * 100:.1f}% of running expenses)."
               if ph else "Every entry names a party.")
    if ctx.capital:
        ct = sum(ctx.total[k] for k in ctx.capital)
        out.append(f"Capital purchases of {m.short(ct)} are kept apart from running expenses.")
    return out


def analyze(ledgers: list[dict], cfg: dict, source: str | None = None) -> dict:
    recs = build_records(ledgers, cfg)
    months = financial_months([r["date"] for r in recs], cfg["financial_year"]["start_month"])
    meta_cfg = cfg["meta"]
    money = Money(meta_cfg.get("currency", "Rs"), meta_cfg.get("number_format", "en-IN"))
    ctx = Context(recs, months, cfg, money)
    run_rules(ctx)
    order = {"high": 0, "medium": 1, "low": 2}
    ctx.flags.sort(key=lambda f: (order[f["sev"]], -f["amount"], f["title"]))
    for i, f in enumerate(ctx.flags):
        f["id"] = i + 1

    grand = sum(ctx.total.values())
    capital = sum(ctx.total[k] for k in ctx.capital)
    checks = balance_check(ledgers)
    led_names = sorted(ctx.by_led, key=lambda k: (-ctx.total[k], k))
    parties = sorted({r["party"] for r in recs})
    pidx = {p: i for i, p in enumerate(parties)}
    lidx = {name: i for i, name in enumerate(led_names)}
    fy = fy_label(months)
    first, last = months[0] + "-01", months[-1]
    y, mo = int(last[:4]), int(last[5:])
    end = (dt.date(y + (mo == 12), mo % 12 + 1, 1) - dt.timedelta(days=1)).isoformat()
    group_names = [g["name"] for g in cfg["groups"]]
    for g in sorted(set(ctx.group.values()) - set(group_names)):
        group_names.append(g)
    highlight = cfg.get("highlight_group")
    if not highlight:
        gt = collections.Counter()
        for led, v in ctx.total.items():
            if led not in ctx.capital:
                gt[ctx.group[led]] += v
        highlight = gt.most_common(1)[0][0] if gt else None
    return {
        "meta": {
            "organisation": meta_cfg["organisation"],
            "books": meta_cfg.get("books") or meta_cfg["organisation"],
            "period": meta_cfg.get("period") or f"{dlong(first)} to {dlong(end)}",
            "fy": fy,
            "source": meta_cfg.get("source") or source or "Tally ledger export",
            "ledgers_read": len(ledgers),
            "balance_ok": sum(1 for c in checks if c[3]),
            "balance_bad": [c[0] for c in checks if not c[3]],
            "entries": len(recs),
            "grand": round(grand),
            "running": round(grand - capital),
            "capital": round(capital),
            "currency": money.cur,
            "number_format": meta_cfg.get("number_format", "en-IN"),
            "scope_note": meta_cfg.get("scope_note"),
            "storage_key": f"tla-volume-{slug(meta_cfg['organisation'])}-{fy}",
            "has_pages": any(r["page"] for r in recs),
        },
        "months": months,
        "groups": group_names,
        "capital_groups": list(cfg["capital_groups"]),
        "highlight_group": highlight,
        "placeholders": sorted(set(cfg["placeholder_parties"]) | {NO_NAME}),
        "thresholds": {k: v for k, v in cfg["thresholds"].items() if isinstance(v, (int, float))},
        "activity": cfg["activity"]["inputs"],
        "ledgers": [{"name": n, "group": ctx.group[n], "total": round(ctx.total[n]),
                     "monthly": [round(x) for x in ctx.monthly[n]], "n": len(ctx.by_led[n])} for n in led_names],
        "parties": parties,
        "recs": [[lidx[r["led"]], r["date"], pidx[r["party"]], r["amt"], r["vch"], r["vtype"], r["page"]]
                 for r in recs],
        "flags": ctx.flags,
        "story": story(ctx),
    }
