"""Reading one filing: the sentence, strike-through, and blocker wording."""
import csv

from trapdoor_engine.contract import ROOT
from trapdoor_engine.edgar import clause_at, has_blocker_wording, read

SRC = {"display_names": ["Acme Corp  (ACM)  (CIK 0000000001)"], "ciks": ["0000000001"], "file_date": "2020-01-01", "form": "8-K", "file_type": "EX-10.1"}
SENT = ("(t) Investments made by any Restricted Subsidiary that is not a Loan Party to the extent such Investments are financed with the "
        "proceeds received by such Restricted Subsidiary from an Investment in such Restricted Subsidiary")


def status(html):
    return read(("id", SRC, "u", html.encode()))


def test_live_sentence_across_tags_and_line_breaks():
    r = status(f"<p>(s) other; {SENT.replace('financed with', 'financed<br>&nbsp;with')}; and (u)</p>")
    assert r["status"] == "present" and r["company"] == "Acme Corp" and r["sentence"].startswith("(t)")


def test_struck_out_sentence_is_not_counted_as_live():
    for a, b in (("<strike>", "</strike>"), ("<s>", "</s>"), ('<font style="text-decoration:line-through">', "</font>")):
        assert status(f"<p>{a}{SENT}{b}</p>")["status"] == "struck out"


def test_other_text_is_not_found():
    assert status("<p>Investments financed with equity proceeds</p>")["status"] == "not found"


def test_blocker_wording_needs_both_ideas_in_one_clause():
    assert has_blocker_wording("no Unrestricted Subsidiary shall own any Material Intellectual Property.")
    assert not has_blocker_wording("Material Intellectual Property is listed. An Unrestricted Subsidiary may exist.")


def test_clause_is_cut_at_the_nearest_stops():
    t = "one; two three. four"
    assert clause_at(t, 5, 8) == "two three"


def test_saved_scan_is_internally_consistent():
    rows = list(csv.DictReader((ROOT / "results" / "clause_t_filings.csv").open()))
    assert len(rows) == 409 and len({r["url"] for r in rows}) == 409
    assert all((r["sentence"] != "") == (r["status"] != "not found") for r in rows)
    assert any(r["cik"] == "1051251" and r["status"] == "struck out" for r in rows)      # J.Crew's own 2017 redline
