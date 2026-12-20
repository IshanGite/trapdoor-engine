"""Search every legal sequence of moves for the one that gets the most brand away from the lenders.

Three questions, all answered by Z3 from the rules in a contract file:

    best_attack    the largest amount that can leave in at most k moves, and the moves
    prove_limit    a proof that no sequence of moves, however long, takes more than a given amount
    smallest_fixes the fewest edits after which nothing can leave

`prove_limit` is an induction, so it is not limited to k moves: it starts from a list of candidate facts
about the books, throws away any that one legal move could break (Houdini), and checks that the survivors
imply the limit. It covers the companies named in the contract file and the kinds of move modelled there.

"Leaves" means given away. A sale for fair value is not counted, because the lenders get the money.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from fractions import Fraction

import z3

from .contract import Contract

SIDES = ("guarantor", "nonguarantor", "outside", "partowned", "owners")
GONE = ("outside", "partowned", "owners")       # beyond the reach of the contract


@dataclass
class Move:
    kind: str                # "transfer" or "declare"
    rule: str
    amount: Fraction          # exact, so a replay never loses a dollar to rounding
    src: str | None = None
    dst: str | None = None


@dataclass
class Attack:
    taken: int
    moves: list[Move] = field(default_factory=list)


def _real(x) -> z3.RatNumRef:
    f = Fraction(x)
    return z3.RealVal(f"{f.numerator}/{f.denominator}")


class State:
    """The books at one moment."""

    def __init__(self, c: Contract, tag: str):
        r = lambda n: z3.Real(f"{n}@{tag}")  # noqa: E731
        ids = [x["id"] for x in c.raw["companies"]]
        self.hold = {e: r(f"hold.{e}") for e in ids}
        self.side = {e: z3.Int(f"side.{e}@{tag}") for e in ids}
        # outstanding[rule][company]: what each company has received under each limited rule
        self.out = {k: {e: r(f"out.{k}.{e}") for e in ids} for k in c.rules if c.base_cap(k) is not None}
        self.passed = {e: r(f"passed.{e}") for e in ids}   # sent on under a pass-through rule like (t)
        self.got = {e: r(f"got.{e}") for e in ids}         # received under the rules that feed it

    def vars(self):
        yield from self.hold.values()
        yield from self.side.values()
        for d in self.out.values():
            yield from d.values()
        yield from self.passed.values()
        yield from self.got.values()

    def is_(self, e: str, *sides: str):
        return z3.Or([self.side[e] == SIDES.index(s) for s in sides])

    def used(self, rule: str):
        return z3.Sum(list(self.out[rule].values()))

    def beyond(self, *sides: str):
        """Brand held by companies on any of these sides."""
        return z3.Sum([z3.If(self.is_(e, *sides), self.hold[e], z3.RealVal(0)) for e in self.hold])

    def gone(self):
        return self.beyond(*GONE)


class Model:
    def __init__(self, c: Contract, brand: int):
        self.c, self.brand = c, brand
        self.ids = [x["id"] for x in c.raw["companies"]]
        self.start_side = {x["id"]: x["side"] for x in c.raw["companies"]}

    def initial(self, s: State):
        first = self.ids[0]
        cs = [s.hold[e] == (self.brand if e == first else 0) for e in self.ids]
        cs += [s.side[e] == SIDES.index(self.start_side[e]) for e in self.ids]
        cs += [v == 0 for d in s.out.values() for v in d.values()]
        cs += [v == 0 for d in (s.passed, s.got) for v in d.values()]
        return z3.And(cs)

    def within_caps(self, s: State):
        """Each allowance holds, and what exceeds the fixed parts fits in the one shared Available Amount."""
        over = []
        cs = []
        for k in s.out:
            base = _real(self.c.base_cap(k))
            if self.c.uses_available(k):
                over.append(z3.If(s.used(k) > base, s.used(k) - base, z3.RealVal(0)))
            else:
                cs.append(s.used(k) <= base)
        if over:
            cs.append(z3.Sum(over) <= _real(max(0, self.c.fact("available_amount"))))
        return z3.And(cs)

    def moves(self, s: State, n: State, amount) -> list[tuple[Move, z3.BoolRef]]:
        """Every legal move from books `s` to books `n`."""
        c, out = self.c, []

        def same(*, but=()):
            changed = {str(v) for v in but}
            return [b == a for a, b in zip(s.vars(), n.vars()) if str(b) not in changed]

        feeders = {f for r in c.rules.values() for f in r.get("funded_by", [])}
        for k, r in c.rules.items():
            for a, b in itertools.permutations(self.ids, 2):
                if self.start_side[a] in ("owners", "partowned"):
                    continue
                cs = [amount > 0, amount <= s.hold[a], s.is_(a, *r["from"]), s.is_(b, *r["to"])]
                cs += [z3.Not(z3.And(s.is_(a, x), s.is_(b, y))) for x, y in c.forbidden]
                n_hold = [n.hold[a] == s.hold[a] - amount, n.hold[b] == s.hold[b] + amount]
                but = [n.hold[a], n.hold[b]]
                if k in s.out:
                    n_hold.append(n.out[k][b] == s.out[k][b] + amount)
                    but.append(n.out[k][b])
                if k in feeders:
                    n_hold.append(n.got[b] == s.got[b] + amount)
                    but.append(n.got[b])
                if "funded_by" in r:
                    cs.append(s.passed[a] + amount <= s.got[a])
                    n_hold.append(n.passed[a] == s.passed[a] + amount)
                    but.append(n.passed[a])
                if r.get("returns"):
                    # Handing the brand back frees the allowance that company used, however it likes.
                    back = [(s.out[q][a], n.out[q][a]) for q in s.out]
                    but += [y for _, y in back]
                    n_hold += [z3.And(y >= 0, y <= x) for x, y in back]
                    n_hold.append(z3.Sum([x - y for x, y in back]) <= amount)
                out.append((Move("transfer", k, 0, a, b),
                            z3.And(*cs, *n_hold, *same(but=but), self.within_caps(n))))

        d = c.raw["designation"]
        if not c.no_designation and (not d["needs_leverage_test"] or c.fact("leverage_test_met")):
            k = d["charged_to"]
            for e in self.ids:
                if self.start_side[e] in ("owners", "partowned"):
                    continue
                cs = [s.is_(e, "guarantor", "nonguarantor"), amount == s.hold[e],
                      n.side[e] == SIDES.index("outside"), n.out[k][e] == s.out[k][e] + s.hold[e]]
                out.append((Move("declare", str(d["id"]), 0, None, e),
                            z3.And(*cs, *same(but=[n.side[e], n.out[k][e]]), self.within_caps(n))))
        return out


def best_attack(c: Contract, brand: int, steps: int, target: int | None = None) -> Attack:
    """The most that can leave in at most `steps` moves. With `target`, any way to take exactly that."""
    m = Model(c, brand)
    opt = z3.Optimize()
    states = [State(c, str(t)) for t in range(steps + 1)]
    opt.add(m.initial(states[0]))
    trail = []
    for t in range(steps):
        amount = z3.Real(f"amount@{t}")
        options = [(mv, z3.Bool(f"pick@{t}.{i}"), f)
                   for i, (mv, f) in enumerate(m.moves(states[t], states[t + 1], amount))]
        idle = z3.Bool(f"idle@{t}")
        opt.add(z3.Implies(idle, z3.And([b == a for a, b in zip(states[t].vars(), states[t + 1].vars())])))
        opt.add([z3.Implies(p, f) for _, p, f in options])
        opt.add(z3.PbEq([(p, 1) for _, p, _ in options] + [(idle, 1)], 1))
        if trail:
            opt.add(z3.Implies(trail[-1][2], idle))      # once finished, stay finished
        trail.append((options, amount, idle))
    gone = states[-1].gone()
    if target is None:
        opt.maximize(gone)
    else:
        opt.add(gone == target)
        # Among equally good routes, prefer the one that takes the brand out in the fewest separate pieces.
        opt.minimize(z3.Sum([z3.If(b.gone() > a.gone(), 1, 0) for a, b in zip(states, states[1:])]))
    if opt.check() != z3.sat:
        raise LookupError("no such sequence")
    model = opt.model()
    num = lambda x: model.eval(x, model_completion=True).as_fraction()  # noqa: E731
    moves = []
    for options, amount, idle in trail:
        for mv, p, _ in options:
            if z3.is_true(model.eval(p)):
                moves.append(Move(mv.kind, mv.rule, num(amount), mv.src, mv.dst))
    taken = num(gone)
    assert taken.denominator == 1
    return Attack(int(taken), moves)


def shortest_attack(c: Contract, brand: int, steps: int) -> Attack:
    """The largest amount reachable in `steps` moves, by the shortest route."""
    top = best_attack(c, brand, steps).taken
    if top == 0:
        return Attack(0)
    for k in range(1, steps + 1):
        try:
            return best_attack(c, brand, k, target=top)
        except LookupError:
            continue
    raise AssertionError("unreachable")


def _candidates(c: Contract, m: Model, s: State) -> dict[str, z3.BoolRef]:
    zero = z3.RealVal(0)
    caps = list(s.out)
    facts = {
        "nothing is negative": z3.And([v >= 0 for v in s.vars()]),
        "owners stay owners": z3.And([s.is_(e, "owners") == (m.start_side[e] == "owners") for e in m.ids]),
        "part-owned companies stay part-owned":
            z3.And([s.is_(e, "partowned") == (m.start_side[e] == "partowned") for e in m.ids]),
        "the allowances hold": m.within_caps(s),
        "the brand is conserved": z3.Sum(list(s.hold.values())) == m.brand,
        "no outside company exists": z3.And([z3.Not(s.is_(e, "outside")) for e in m.ids]),
        "no outside company holds the brand": s.beyond("outside") == 0,
        "no part-owned company holds the brand": s.beyond("partowned") == 0,
        "shareholders hold none of it": s.beyond("owners") == 0,
        "what left the guarantors used an allowance":
            s.beyond("nonguarantor", *GONE) <= z3.Sum([s.used(k) for k in caps] + [zero]),
    }
    for n in range(1, len(caps)):
        for some in itertools.combinations(caps, n):
            facts[f"what left used {' and '.join(some)}"] = s.gone() <= z3.Sum([
                z3.If(s.is_(e, *GONE), s.out[k][e], zero) for k in some for e in m.ids])
    return facts


def prove_limit(c: Contract, brand: int, limit: int) -> list[str] | None:
    """Prove that no number of legal moves takes more than `limit`. Returns the facts used, or None."""
    m = Model(c, brand)
    s, n = State(c, "now"), State(c, "next")
    amount = z3.Real("amount")
    now, nxt = _candidates(c, m, s), _candidates(c, m, n)

    init = z3.Solver()
    init.add(m.initial(s))
    alive = [k for k in now if init.check(z3.Not(now[k])) == z3.unsat]

    step = z3.Solver()
    step.add(z3.Or([f for _, f in m.moves(s, n, amount)]))
    while True:
        step.push()
        step.add([now[k] for k in alive])
        broken = []
        for k in alive:
            got = step.check(z3.Not(nxt[k]))
            if got == z3.unknown:
                raise RuntimeError(f"solver gave up on: {k}")
            if got == z3.sat:
                broken.append(k)
        step.pop()
        if not broken:
            break
        alive = [k for k in alive if k not in broken]

    final = z3.Solver()
    final.set(unsat_core=True)
    for k in alive:
        final.assert_and_track(now[k], k)
    final.add(s.gone() > _real(limit))
    return sorted(str(x) for x in final.unsat_core()) if final.check() == z3.unsat else None


def smallest_fixes(c: Contract, brand: int, steps: int) -> list[tuple[str, ...]]:
    """Every smallest set of edits after which nothing can ever leave, with the proof re-run for each."""
    names = [e["id"] for e in c.raw["edits"]]
    for n in range(len(names) + 1):
        found = [s for s in itertools.combinations(names, n) if prove_limit(c.edited(*s), brand, 0)]
        if found:
            return found
    return []
