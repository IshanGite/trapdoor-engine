"""python demo/build.py    puts the saved results and the scan into demo/template.html and writes demo/index.html"""
import csv
import html
import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
c = yaml.safe_load((ROOT / "contracts" / "jcrew-2014.yaml").read_text())
res = json.loads((ROOT / "results" / "jcrew-2014.json").read_text())
rows = list(csv.DictReader((ROOT / "results" / "clause_t_filings.csv").open()))

page_of = {k.split("|")[0]: v["page"] for k, v in reversed(res["cites"].items())}
rules = {r["id"]: {"say": r["plain"], "page": page_of[r["id"]]} for r in [*c["transfers"], c["designation"]]}
names = [e["id"] for e in c["edits"]]


def route(r: dict) -> list:
    """[rule, from, to, $ million]. The first overseas company used is always called A."""
    first = next((x for m in r["moves"] for x in (m["src"], m["dst"]) if x and x.startswith("overseas")), "overseas_1")
    swap = {"overseas_1": "overseas_2", "overseas_2": "overseas_1"} if first == "overseas_2" else {}
    n = lambda x: swap.get(x, x)  # noqa: E731
    return [[m["rule"], n(m["src"]), n(m["dst"]), round(m["amount"] / 1e6)] for m in r["moves"]]


table = {}
for r in res["every_repair"]:
    # As signed, two routes tie at $250m. Show the one J.Crew's own resembled.
    table[sum(1 << names.index(e) for e in r["edits"])] = [r["taken"] // 10**6, route(r if r["edits"] else res["what_if"][0])]

latest, struck = {}, {}
for r in rows:
    if r["status"] == "present":
        latest[r["cik"]] = r
    elif r["status"] == "struck out":
        struck[r["cik"]] = r["filed"]
firms = [[r["company"], r["filed"], "crossed out later" if struck.get(k, "") > r["filed"] else "yes" if r["blocker_wording"] == "1" else "no", r["url"]]
         for k, r in sorted(latest.items(), key=lambda x: x[1]["filed"], reverse=True)]
years = {}
for r in rows:
    if r["status"] == "present":
        years[r["filed"][:4]] = years.get(r["filed"][:4], 0) + 1

data = {"rules": rules, "fixes": [[e["id"], e["title"], bool(e.get("lenders_2017"))] for e in c["edits"]], "table": table, "brand": round(res["brand"] / 1e6),
        "url": c["source"]["url"], "firms": firms, "years": sorted(years.items())}

t = (ROOT / "demo" / "template.html").read_text()
gloss = yaml.safe_load((ROOT / "demo" / "glossary.yaml").read_text())
used = set()


def term(m: re.Match) -> str:
    key, shown = m[1], m[2] or m[1]
    if key not in gloss:
        raise KeyError(f"no glossary entry: {key}")
    used.add(key)
    return f'<a class="t" href="#g-{key.replace(" ", "-")}" data-k="{html.escape(key)}">{shown}</a>'


t = re.sub(r"\[\[([A-Za-z0-9][^\]|]*)(?:\|([^\]]+))?\]\]", term, t)
t = t.replace("__GLOSSARY__", "".join(f'<div id="g-{k.replace(" ", "-")}"><dt>{html.escape(v.get("name", k[0].upper() + k[1:]))}</dt><dd>{html.escape(v["is"])}</dd></div>'
                                       for k, v in sorted(gloss.items(), key=lambda x: x[0].lower())))
t = t.replace("__DATA__", json.dumps(data, separators=(",", ":"), ensure_ascii=False).replace("<", "\\u003c"))
(ROOT / "demo" / "index.html").write_text(t)
print(len(t), "bytes;", len(gloss), "terms;", len(firms), "companies; terms never linked:", sorted(set(gloss) - used))
