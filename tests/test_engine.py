"""The solver, the proof and the referee agree, and each would notice if the others were wrong."""
import itertools
import json
from fractions import Fraction

import pytest

from trapdoor_engine.attack import BRAND, STEPS
from trapdoor_engine.contract import ROOT, Contract
from trapdoor_engine.referee import Foul, Ledger, random_play, replay
from trapdoor_engine.solve import Move, best_attack, prove_limit, shortest_attack, smallest_fixes

C = Contract.load("contracts/jcrew-2014.yaml")
M = 1_000_000
SAVED = json.loads((ROOT / "results" / "jcrew-2014.json").read_text())
JCREW_ROUTE = [Move("transfer", "7.02(c)(iv)", Fraction(150 * M), "brand_owner", "overseas_1"),
               Move("transfer", "7.02(n)", Fraction(100 * M), "brand_owner", "overseas_1"),
               Move("declare", "6.14", Fraction(0), None, "overseas_2"),
               Move("transfer", "7.02(t)", Fraction(250 * M), "overseas_1", "overseas_2")]


def test_250_million_can_leave_and_not_a_dollar_more():
    a = shortest_attack(C, BRAND, STEPS)
    assert a.taken == 250 * M and replay(C, BRAND, a.moves) == 250 * M
    assert prove_limit(C, BRAND, 250 * M)
    assert prove_limit(C, BRAND, 250 * M - 1) is None


def test_jcrews_own_kind_of_route_passes_the_referee():
    assert replay(C, BRAND, JCREW_ROUTE) == 250 * M


def test_without_part_owned_companies_the_route_needs_a_declaration():
    c = C.without("part_owned")
    a = shortest_attack(c, BRAND, STEPS)
    assert a.taken == 250 * M and any(m.kind == "declare" for m in a.moves)
    assert prove_limit(c.with_facts(leverage_test_met=False), BRAND, 0)


def test_spare_available_amount_adds_dollar_for_dollar():
    c = C.with_facts(available_amount=25 * M)
    a = shortest_attack(c, BRAND, STEPS)
    assert a.taken == 275 * M == replay(c, BRAND, a.moves)
    assert prove_limit(c, BRAND, 275 * M)


def test_a_small_brand_leaves_whole():
    assert best_attack(C, 60 * M, 3).taken == 60 * M


def test_only_one_pair_of_repairs_stops_everything():
    assert smallest_fixes(C, BRAND, STEPS) == [("consent", "ban_anyone")]


def test_extra_companies_do_not_help_the_borrower():
    assert prove_limit(C.with_more(1), BRAND, 250 * M)
    assert prove_limit(C.edited("consent", "ban_anyone").with_more(2), BRAND, 0)


def test_random_legal_play_never_beats_the_proved_limit():
    """No solver here. If the solver missed a rule of the game, random play could get past it."""
    for r in SAVED["every_repair"]:
        c = C.edited(*r["edits"])
        assert random_play(c, BRAND, games=300, length=12, seed=5) <= r["taken"], r["edits"]
    assert random_play(C, BRAND, games=6000, length=12, seed=5) >= 240 * M      # and it does come close


def test_saved_results_replay_and_cover_every_combination():
    names = [e["id"] for e in C.raw["edits"]]
    want = [list(s) for n in range(len(names) + 1) for s in itertools.combinations(names, n)]
    assert [r["edits"] for r in SAVED["every_repair"]] == want
    for r in SAVED["every_repair"]:
        moves = [Move(**m) for m in r["moves"]]
        assert replay(C.edited(*r["edits"]), BRAND, moves) == r["taken"]
    assert SAVED["lenders_2017"]["taken"] == 10 * M


@pytest.mark.parametrize("i,change,why", [
    (0, {"amount": Fraction(150 * M + 1)}, "over the limit"),
    (1, {"amount": Fraction(100 * M + 1)}, "over the limit"),
    (3, {"amount": Fraction(250 * M + 1)}, "does not hold"),
    (3, {"src": "brand_owner"}, "does not allow"),
    (3, {"rule": "7.02(c)(iv)"}, "does not allow"),
])
def test_the_referee_calls_illegal_moves(i, change, why):
    moves = [Move(**{**m.__dict__, **(change if j == i else {})}) for j, m in enumerate(JCREW_ROUTE)]
    with pytest.raises(Foul, match=why):
        replay(C, BRAND, moves)


@pytest.mark.parametrize("edit,why", [("strike_t", "not in this contract"), ("cut_150", "over the limit"), ("cut_100", "over the limit"),
                                      ("consent", "not allowed to declare"), ("ban_unrestricted", "banned"), ("ban_anyone", "banned")])
def test_each_repair_stops_the_original_route(edit, why):
    with pytest.raises(Foul, match=why):
        replay(C.edited(edit), BRAND, JCREW_ROUTE)


def test_clause_t_only_passes_on_what_came_in_under_the_clauses_it_names():
    c = C.edited()
    c.rules["7.02(t)"]["funded_by"] = ["7.02(n)"]        # so the $150m can reach an overseas company but go no further
    assert best_attack(c, BRAND, STEPS).taken == 100 * M


def test_handing_the_brand_back_frees_the_allowance():
    led = Ledger(C, BRAND)
    led.transfer("7.02(c)(iv)", "brand_owner", "overseas_1", 150 * M)
    with pytest.raises(Foul):
        led.transfer("7.02(c)(iv)", "brand_owner", "overseas_1", 1)
    led.transfer("7.02(c)(iii)", "overseas_1", "brand_owner", 50 * M)
    led.transfer("7.02(c)(iv)", "brand_owner", "overseas_1", 50 * M)
    assert led.gone() == 0
