# Trapdoor engine

**Give it a loan contract. It plays the borrower's sharpest lawyer, finds the most that can legally be taken from the lenders, and proves nobody can take more.**

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/leak-dark.svg">
  <img src="docs/img/leak-light.svg" alt="Most of the J.Crew brand that can legally leave the lenders, in millions of dollars. As signed: 250. After crossing out the famous clause: 100. After the lenders' actual 2017 changes: 10. After the two-rule fix the engine found: 0.">
</picture>

**[Play it in your browser](https://ishangite.github.io/trapdoor-engine/)**: pick a fix and watch the solver find the next way out. Every term is explained.

In December 2016 J.Crew moved most of its own brand name, the thing its lenders were counting on, out of their reach. It valued the piece at "approximately $250 million". It said the contract allowed it, and lenders have called this kind of gap a "trapdoor" ever since.

This engine reads the rules of that 2014 contract as logic and answers three questions:

1. **What is the worst that can happen?** $250,000,000 can leave, in as few as three moves.
2. **Are you sure?** Yes, for the rules it models. It proves that no sequence of moves, of any length, gets more out.
3. **What fixes it?** It tries all 64 combinations of six changes. Crossing out the famous clause still leaves a $100m hole. The lenders' real 2017 repair still leaves $10m. Exactly one pair of changes closes it.

The same sentence turned up in SEC filings from **99 companies**, 16 of those filings in 2026.

## Why this is hard

| Problem | How it is solved | In plain words |
|---|---|---|
| About 430 million possible four-move plays, each with free dollar amounts | Bounded model checking and optimisation with Z3, an SMT solver | A solver reasons about every move at once instead of trying them one by one |
| "We searched and found nothing worse" is not a proof | An inductive invariant, found automatically by discarding any candidate fact a legal move can break | Find facts that stay true whatever anyone does, then show they cap the loss |
| A wrong model gives confident wrong answers | Every rule carries its sentence from the filing, and tests check the quote and the number | You can trace each rule to a page of the contract |
| Solvers and their users make mistakes | A separate referee replays each route in exact fractions, and random legal play tries to beat the limit | A second program that shares none of the solver's logic checks the answer |

## Every single fix, and the pair that works

Dollars of the brand that can still leave, after each change to the contract:

| Change | $m |
|---|---|
| As signed | 250 |
| Delete 7.02(t), the trapdoor clause | 100 |
| Cut the $150m basket to $40m | 140 |
| Cut the $100m basket to $10m | 160 |
| Lenders must consent before a subsidiary is made unrestricted | 250 |
| No gifts to unrestricted subsidiaries | 250 |
| No gifts to anyone the contract does not bind | 100 |
| The lenders' actual 2017 changes (the first four together) | 10 |
| **Consent + no gifts to anyone the contract does not bind** | **0** |

The last row is the only pair of these six changes that reaches zero, and no single one does. All 64 combinations are in `results/jcrew-2014.json`.

Banning gifts to unrestricted subsidiaries alone changes nothing, because a part-owned company was never bound by the contract and does not have to be designated.

## How it works

1. `contracts/jcrew-2014.yaml` holds the parties, the rules and the possible changes. Each rule carries its sentence from the filed contract. The tests check every quote against the filing, and every number against its quote.
2. `solve.py` turns the rules into a Z3 model and maximises what leaves in up to four moves.
3. It then proves the limit for any number of moves by induction: start with candidate facts about the books, drop any that one legal move can break, and check that the rest imply the limit.
4. `referee.py` replays every route in exact fractions without using the solver, and plays random legal games that must never beat the limit.
5. `attack.py` does this for all 64 combinations of changes and for four what-if cases.

"Leaves" means given away to a party the contract does not bind. A sale at fair value does not count.

## What it was told

The solver gets rules from the 2014 contract, one balance-sheet fact and a size for the brand, not the route or the answer. The size ($347m) is worked out from J.Crew's later filing, but any brand worth more than $250m gives the same limit. The rules were chosen by someone who knew the story.

## Run it

```
pip install -e ".[dev]"
python -m trapdoor_engine.attack     # about 90 seconds, writes results/jcrew-2014.json
python -m pytest -q                  # about 70 seconds
python demo/build.py                 # writes demo/index.html, a playable version with every term explained
python docs/chart.py                 # redraws the chart above
```

`edgar.py` searches SEC filings for the 7.02(t) sentence. It needs your own contact details in the `SEC_USER_AGENT` environment variable, as the SEC asks.

## The open question

Section 6.14 lets J.Crew make a subsidiary unrestricted only if its leverage ratio is at most 6.0x. Reported EBITDA of about $201m against about $1,512m of net debt gives roughly 7.5x. The contract's own definition allows add-backs, and J.Crew said it complied. The filings do not settle it.

The $250m does not depend on the answer: a route through a part-owned company needs no designation. The route that looks like J.Crew's does depend on it. If the test fails and the part-owned route is also excluded, nothing can leave.

## What it does not cover

- **The available amount.** J.Crew does not publish it, so the model uses zero. Every extra dollar raises the limit by a dollar: $25m gives $275m.
- **The rest of the contract.** Only rules that move property or change who is bound are modelled. Section 7.08 on deals with affiliates is not; the contract offers ways to satisfy it.
- **Courts.** It shows what the modelled words permit, not what a judge would allow. It is not legal advice.
- **Other contracts.** One contract is encoded. Another needs its own YAML file, and possibly new kinds of rule.

## The same sentence elsewhere

`results/clause_t_filings.csv` lists 409 SEC documents that matched a search for the sentence: 398 contain it, 7 show it struck out, and 4 could not be confirmed. They come from 99 registrants between 2007 and 2026, and 233 were filed after J.Crew's July 2017 amendment. Some registrants are affiliates of each other, and some documents are drafts, amendments or repeats. The sentence does not by itself make a contract exploitable, and a filing does not show that a loan is still outstanding.

## Source

[J.Crew's 2014 amended and restated credit agreement](https://www.sec.gov/Archives/edgar/data/1051251/000156459014000667/jcg-ex10_201403057.htm), filed with the SEC. A text copy is in `sources/`.

## Related

[trapdoor-marks](https://github.com/IshanGite/trapdoor-marks) asks the next question: once a loan is made, do the lenders agree on what it is worth? It rebuilds 1.25 million holding records from SEC filings to find out.

## Licence

MIT or Apache 2.0, at your choice. The credit agreement in `sources/` is a public SEC filing and is not covered by either.
