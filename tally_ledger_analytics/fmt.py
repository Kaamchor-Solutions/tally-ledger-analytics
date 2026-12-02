"""Money and date wording used in generated flag text."""
from __future__ import annotations

import datetime as dt


def group_digits(n: int, indian: bool) -> str:
    s = str(abs(n))
    if indian and len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts + [tail])
    elif not indian:
        s = f"{abs(n):,}"
    return ("-" if n < 0 else "") + s


class Money:
    def __init__(self, currency: str = "Rs", number_format: str = "en-IN"):
        self.cur = currency
        self.indian = number_format == "en-IN"

    def full(self, x: float) -> str:
        n = int(round(x))
        sign = "-" if n < 0 else ""
        return f"{sign}{self.cur} {group_digits(abs(n), self.indian)}"

    def short(self, x: float) -> str:
        a, sign = abs(x), "-" if x < 0 else ""
        if self.indian:
            if a >= 1e7:
                return f"{sign}{self.cur} {a / 1e7:.2f} crore"
            if a >= 1e5:
                return f"{sign}{self.cur} {a / 1e5:.1f} lakh"
        else:
            if a >= 1e6:
                return f"{sign}{self.cur} {a / 1e6:.2f} million"
            if a >= 1e4:
                return f"{sign}{self.cur} {a / 1e3:.0f} thousand"
        return self.full(x)


def dlong(d: str) -> str:
    x = dt.date.fromisoformat(d)
    return f"{x.day} {x.strftime('%B %Y')}"


def month_name(m: str) -> str:
    return dt.date.fromisoformat(m + "-01").strftime("%B %Y")


def plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"
