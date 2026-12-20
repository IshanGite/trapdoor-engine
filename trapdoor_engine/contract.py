"""Load a contract file, apply edits to it, and check it against the text it claims to quote."""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Cite:
    """Where a quotation sits in the filed contract."""
    quote: str
    line: int
    page: int | None


class Contract:
    def __init__(self, raw: dict, edits: tuple[str, ...] = ()):
        self.raw, self.edits = copy.deepcopy(raw), tuple(edits)
        self.rules = {r["id"]: r for r in self.raw["transfers"]}
        self.forbidden: list[tuple[str, str]] = []
        self.no_designation = False
        known = {e["id"]: e for e in self.raw["edits"]}
        for name in edits:
            e = known[name]
            for c in e.get("disable", []):
                del self.rules[c]
            for c, cap in e.get("caps", {}).items():
                self.rules[c]["cap"] = cap
            self.forbidden += [(a, b) for f in e.get("forbid", []) for a in f["from"] for b in f["to"]]
            self.no_designation |= e.get("forbid_designation", False)

    @classmethod
    def load(cls, path: str | Path) -> "Contract":
        return cls(yaml.safe_load((ROOT / path).read_text()))

    def edited(self, *edits: str) -> "Contract":
        return Contract(self.raw, edits)

    def with_facts(self, **facts) -> "Contract":
        raw = copy.deepcopy(self.raw)
        for k, v in facts.items():
            raw["facts"][k]["value"] = v
        return Contract(raw, self.edits)

    def without(self, *companies: str) -> "Contract":
        raw = copy.deepcopy(self.raw)
        raw["companies"] = [c for c in raw["companies"] if c["id"] not in companies]
        return Contract(raw, self.edits)

    def with_more(self, extra: int) -> "Contract":
        """The same contract with `extra` more companies of each kind J.Crew could create."""
        raw = copy.deepcopy(self.raw)
        for i in range(extra):
            raw["companies"] += [{"id": f"{s}_x{i}", "side": s, "name": s}
                                 for s in ("guarantor", "nonguarantor", "partowned")]
        return Contract(raw, self.edits)

    def fact(self, name: str):
        return self.raw["facts"][name]["value"]

    def base_cap(self, rule_id: str) -> Fraction | None:
        """The fixed part of an allowance in dollars (before the shared Available Amount). None = no limit."""
        cap = self.rules[rule_id].get("cap")
        if cap is None:
            return None
        pct = Fraction(str(cap.get("percent_of_assets", 0))) / 100 * self.fact("total_assets")
        return max(Fraction(cap.get("floor", 0)), pct - cap.get("less", 0))

    def uses_available(self, rule_id: str) -> bool:
        cap = self.rules[rule_id].get("cap") or {}
        return bool(cap.get("available_amount")) and (
            not cap.get("leverage_for_available") or self.fact("leverage_test_met"))

    # -- citations --------------------------------------------------------------------------------------
    def quoted(self) -> list[tuple[str, str]]:
        """Every (clause, quotation) in the file."""
        out = []
        for r in [*self.raw["transfers"], self.raw["designation"], *self.raw["support"]]:
            out += [(str(r["id"]), q) for q in (r["quote"], *r.get("also", []))]
        return out

    def cite(self, quote: str) -> Cite:
        lines = (ROOT / self.raw["source"]["text"]).read_text().splitlines()
        for i, line in enumerate(lines):
            if quote in line:
                # The filing prints each page number alone on a line at the foot of the page.
                foot = next((x for x in lines[i:i + 200] if re.fullmatch(r"\d{1,3}", x)), None)
                return Cite(quote, i + 1, int(foot) if foot else None)
        raise LookupError(f"not in the contract word for word: {quote[:80]}")
