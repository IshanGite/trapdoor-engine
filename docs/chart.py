"""Draw the README chart from results/jcrew-2014.json. Run: python docs/chart.py"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BARS = [("The contract as signed", []),
        ("Cross out the famous clause", ["strike_t"]),
        ("What the lenders really changed in 2017", ["strike_t", "cut_150", "cut_100", "consent"]),
        ("The two-rule fix the engine found", ["consent", "ban_anyone"])]
THEMES = {"light": ("#1f2328", "#59636e", "#b3372b", "#1a7f37"), "dark": ("#f0f6fc", "#9198a1", "#e5695c", "#3fb950")}

taken = {frozenset(r["edits"]): r["taken"] / 1e6 for r in json.loads((ROOT / "results" / "jcrew-2014.json").read_text())["every_repair"]
         if not r["without"] and not r["facts"]}
for theme, (ink, soft, red, green) in THEMES.items():
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 262" font-family="-apple-system,Segoe UI,Helvetica,Arial,sans-serif" role="img">',
           f'<text x="0" y="22" font-size="19" font-weight="600" fill="{ink}">How much of the J.Crew brand can still legally leave the lenders?</text>',
           f'<text x="0" y="44" font-size="14" fill="{soft}">Proven maximum after each change to the 2014 loan contract, $ million</text>']
    for i, (label, edits) in enumerate(BARS):
        v, y = taken[frozenset(edits)], 64 + i * 49
        w = v / 250 * 464
        out.append(f'<text x="0" y="{y + 25}" font-size="15" fill="{ink}">{label}</text>')
        if v:
            out.append(f'<path d="M304 {y + 7}h{w - 4:.0f}q4 0 4 4v20q0 4 -4 4h-{w - 4:.0f}z" fill="{red}"/>')
        out.append(f'<text x="{304 + w + 10:.0f}" y="{y + 26}" font-size="17" font-weight="600" fill="{ink if v else green}">{f"${v:.0f}m" if v else "$0. Nothing can leave."}</text>')
    out.append(f'<path d="M304 64v196" stroke="{soft}" stroke-width="1"/></svg>')
    (ROOT / "docs" / "img" / f"leak-{theme}.svg").write_text("\n".join(out) + "\n")
