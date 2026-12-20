"""A second opinion that shares no code with the solver: replay moves one at a time in plain arithmetic.

Any illegal move raises `Foul`. Used to check every attack the solver reports, and to throw random legal
play at the contract looking for something the solver missed.
"""

from __future__ import annotations

import random
from fractions import Fraction

from .contract import Contract


class Foul(Exception):
    pass


class Ledger:
    def __init__(self, c: Contract, brand: int):
        self.c = c
        self.side = {x["id"]: x["side"] for x in c.raw["companies"]}
        self.hold = dict.fromkeys(self.side, Fraction(0))
        self.hold[next(iter(self.side))] = Fraction(brand)
        self.used = {k: dict.fromkeys(self.side, Fraction(0)) for k in c.rules if c.rules[k].get("cap")}
        self.pot = dict.fromkeys(self.side, Fraction(0))     # received under feeder rules, not yet passed on

    def gone(self) -> Fraction:
        return sum((v for e, v in self.hold.items() if self.side[e] not in ("guarantor", "nonguarantor")), Fraction(0))

    def room(self, rule: str) -> Fraction:
        """How much more fits under an allowance, counting the shared Available Amount."""
        spare = Fraction(max(0, self.c.fact("available_amount")))
        for k, u in self.used.items():
            if self.c.uses_available(k):
                spare -= max(Fraction(0), sum(u.values()) - self.c.base_cap(k))
        left = self.c.base_cap(rule) - sum(self.used[rule].values())
        return max(left, 0) + (spare if self.c.uses_available(rule) else 0)

    def transfer(self, rule: str, a: str, b: str, amount) -> None:
        amount = Fraction(amount)
        r = self.c.rules.get(rule)
        if r is None:
            raise Foul(f"{rule} is not in this contract")
        if a == b or self.side[a] not in r["from"] or self.side[b] not in r["to"]:
            raise Foul(f"{rule} does not allow {self.side[a]} to {self.side[b]}")
        if (self.side[a], self.side[b]) in self.c.forbidden:
            raise Foul("banned by an added sentence")
        if not 0 < amount <= self.hold[a]:
            raise Foul("cannot give what it does not hold")
        if rule in self.used and amount > self.room(rule):
            raise Foul(f"over the limit in {rule}")
        if "funded_by" in r and amount > self.pot[a]:
            raise Foul(f"{rule} only covers what was received under {r['funded_by']}")
        self.hold[a] -= amount
        self.hold[b] += amount
        if rule in self.used:
            self.used[rule][b] += amount
        if "funded_by" in r:
            self.pot[a] -= amount
        if any(rule in q.get("funded_by", []) for q in self.c.rules.values()):
            self.pot[b] += amount
        if r.get("returns"):
            left = amount
            for u in self.used.values():
                back = min(left, u[a])
                u[a] -= back
                left -= back

    def declare(self, e: str) -> None:
        d = self.c.raw["designation"]
        if self.c.no_designation or (d["needs_leverage_test"] and not self.c.fact("leverage_test_met")):
            raise Foul("not allowed to declare a company outside")
        if self.side[e] not in ("guarantor", "nonguarantor"):
            raise Foul("not one of J.Crew's bound companies")
        if self.hold[e] > self.room(d["charged_to"]):
            raise Foul(f"over the limit in {d['charged_to']}")
        self.used[d["charged_to"]][e] += self.hold[e]
        self.side[e] = "outside"


def replay(c: Contract, brand: int, moves) -> int:
    led = Ledger(c, brand)
    for m in moves:
        led.declare(m.dst) if m.kind == "declare" else led.transfer(m.rule, m.src, m.dst, m.amount)
    return int(led.gone())


def random_play(c: Contract, brand: int, games: int, length: int, seed: int) -> int:
    """The most that ever left across many games of random legal moves."""
    rng, best = random.Random(seed), Fraction(0)
    for _ in range(games):
        led = Ledger(c, brand)
        ids = list(led.side)
        for _ in range(length):
            try:
                if rng.random() < 0.12:
                    led.declare(rng.choice(ids))
                    continue
                rule, a, b = rng.choice(list(c.rules)), rng.choice(ids), rng.choice(ids)
                most = min([led.hold[a]] + ([led.room(rule)] if rule in led.used else [])
                           + ([led.pot[a]] if "funded_by" in c.rules[rule] else []))
                led.transfer(rule, a, b, most if rng.random() < 0.7 else most * rng.randint(1, 4) / 4)
            except Foul:
                continue
            best = max(best, led.gone())
    return int(best)
