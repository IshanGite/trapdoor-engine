"""python -m trapdoor_engine.attack [contract]    attack a contract, try every set of repairs, write results/<id>.json"""

from __future__ import annotations

import concurrent.futures as cf
import itertools
import json
import sys
from dataclasses import asdict

from .contract import ROOT, Contract
from .referee import replay
from .solve import prove_limit, shortest_attack

STEPS = 4
BRAND = 347_029_000     # J.Crew: 72.04% was worth about $250 million. Any brand worth more than the limit gives the same answer.


def solve(job: tuple[str, tuple[str, ...], tuple[str, ...], dict]) -> dict:
    path, edits, leave_out, facts = job
    c = Contract.load(path).edited(*edits).without(*leave_out).with_facts(**facts)
    a = shortest_attack(c, BRAND, STEPS)
    proof = prove_limit(c, BRAND, a.taken)
    if proof is None:
        raise SystemExit(f"no proof for {edits}: {a.taken} may not be the maximum")
    assert replay(c, BRAND, a.moves) == a.taken, "the referee disagrees with the solver"
    return {"edits": list(edits), "without": list(leave_out), "facts": facts, "taken": a.taken,
            "moves": [asdict(m) | {"amount": round(m.amount)} for m in a.moves], "proof_uses": proof}


def main() -> None:
    path = sys.argv[1] if len(sys.argv) > 1 else "contracts/jcrew-2014.yaml"
    c = Contract.load(path)
    for _, q in c.quoted():
        c.cite(q)
    names = [e["id"] for e in c.raw["edits"]]
    jobs = [(path, s, (), {}) for n in range(len(names) + 1) for s in itertools.combinations(names, n)]
    extra = [(path, (), ("part_owned",), {}),                                # J.Crew's own route
             (path, (), (), {"leverage_test_met": False}),                   # the open question
             (path, (), ("part_owned",), {"leverage_test_met": False}),
             (path, (), (), {"available_amount": 25_000_000})]
    # A fresh process per job: the route Z3 picks among equals depends on what the process solved before.
    with cf.ProcessPoolExecutor(max_tasks_per_child=1) as ex:
        done = list(ex.map(solve, jobs + extra))
    table, side = done[:len(jobs)], done[len(jobs):]
    lenders = [e["id"] for e in c.raw["edits"] if e.get("lenders_2017")]
    fixes = [r["edits"] for r in table if r["taken"] == 0]
    fewest = min(map(len, fixes), default=0)
    out = {"contract": c.raw["id"], "brand": BRAND, "steps_searched": STEPS,
           "every_repair": table, "what_if": side,
           "smallest_repairs": [f for f in fixes if len(f) == fewest],
           "lenders_2017": next(r for r in table if r["edits"] == lenders),
           "cites": {i + "|" + q: asdict(c.cite(q)) for i, q in c.quoted()}}
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / f"{c.raw['id']}.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    for r in [table[0], *side, *table[1:]]:
        print(f"{r['taken']:>13,}  {'+'.join(r['edits']) or 'as signed'} {r['without'] or ''} {r['facts'] or ''}")
    print("smallest repairs that reach zero:", out["smallest_repairs"])
    for r in (side[0], table[0]):
        print("route:", *[f"{m['rule']} {m['src'] or ''}>{m['dst']} {m['amount']:,}" for m in r["moves"]], sep="\n   ")


if __name__ == "__main__":
    main()
