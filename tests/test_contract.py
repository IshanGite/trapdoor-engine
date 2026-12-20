"""The contract file says only what the filed contract says."""
import hashlib
import re

from trapdoor_engine.contract import ROOT, Contract

C = Contract.load("contracts/jcrew-2014.yaml")


def test_every_quote_is_in_the_filed_contract_word_for_word():
    quotes = C.quoted()
    assert len(quotes) >= 15
    for _, q in quotes:
        assert C.cite(q).page


def test_every_number_is_in_its_own_quote():
    for r in C.raw["transfers"]:
        text = " ".join([r["quote"], *r.get("also", [])])
        cap = r.get("cap", {})
        for key in ("floor", "less"):
            if key in cap:
                assert f"${cap[key]:,}" in text, (r["id"], key)
        if "percent_of_assets" in cap:
            assert f"{cap['percent_of_assets']:.2f}%" in text, r["id"]


def test_the_contract_text_is_the_copy_that_was_checked():
    sha = hashlib.sha256((ROOT / C.raw["source"]["text"]).read_bytes()).hexdigest()
    assert sha == "ae45c4d6566f93dbab08b6a7b555949bc7fe1c1069bff50cd94004ce0ca5904e"


def test_allowances_in_dollars():
    assert C.base_cap("7.02(c)(iv)") == 150_000_000       # the fixed sum beats 4% of assets ($60.0m)
    assert C.base_cap("7.02(n)") == 100_000_000
    assert C.base_cap("7.06(k)") == 0                     # 2.5% of assets is below the 2014 starting figure
    assert C.base_cap("7.02(t)") is None                  # no limit of its own


def test_edit_wording_names_a_clause_that_exists():
    for e in C.raw["edits"]:
        for clause in re.findall(r"Section (7\.02\((?:t|n|c)\)(?:\(iv\))?)", e["text"]):
            assert clause in C.rules
