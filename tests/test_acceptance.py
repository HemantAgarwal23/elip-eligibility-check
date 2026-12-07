"""Acceptance tests (BUILD_PLAN §12). Run offline: extractions come from .cache/ or data/extractions.json."""
import os
import re
from datetime import date

import pytest

os.environ.pop("GEMINI_API_KEY", None)   # prove no API call is needed

from src.data import load_jd, load_jobs, load_labels, load_profile   # noqa: E402
from src.dedupe import dedupe   # noqa: E402
from src.eval import evaluate   # noqa: E402
from src.extract import _norm, evidence_parts, extract   # noqa: E402
from src.gate import decide, year_of_study   # noqa: E402

JOBS = {j.id: j for j in load_jobs()}
PROFILE = load_profile()


def gate(job_id):
    job = JOBS[job_id]
    fields, _ = extract(load_jd(job), job.id, job.title, allow_api=False)
    return decide(PROFILE, fields, job.posted_date or job.status_checked_on, load_jd(job))


@pytest.fixture(scope="module")
def rows():
    return {r.job.id: r for r in evaluate(allow_api=False)}


def test_year_of_study():
    assert year_of_study(2027, date(2026, 11, 20)) == "final"
    assert year_of_study(2027, date(2026, 6, 1)) == "penultimate"
    assert year_of_study(2027, date(2027, 9, 1)) == "graduated"
    assert year_of_study(2027, date(2026, 11, 20), degree_completed=True) == "graduated"


def test_google_fde_hidden_penultimate():
    d = gate("google-fde-intern-2027")
    assert d.status == "HIDDEN" and "penultimate" in d.reason.lower()


def test_scg_completed_degree():
    d = gate("scg-sde")
    assert d.status in ("HIDDEN", "UNSURE") and "degree" in d.reason.lower()


def test_mintoak_hidden_noida():
    d = gate("mintoak-python-intern")
    assert d.status == "HIDDEN"
    assert d.reason == "Only for candidates from Noida; you're based in Bengaluru."


def test_bofa_eligible_but_closed(rows):
    r = rows["bofa-swe-apprentice"]
    assert r.decision.status != "HIDDEN"      # gate passes (Class of 2027, B.E.)
    assert r.excluded == "closed"             # excluded by the separate status check


def test_arthrex_eligible():
    assert gate("arthrex-data-engineer-intern").status == "ELIGIBLE"


@pytest.mark.parametrize("a,b", [("pg-data-engineer-instahyre", "pg-data-engineer-linkedin"),
                                 ("google-fde-intern-2027", "google-fde-internship")])
def test_dedupe_merges(a, b):
    groups = dedupe(list(JOBS.values()))
    assert b in groups.get(a, []) or a in groups.get(b, [])


def test_zero_false_hides(rows):
    labels = load_labels()
    wrong = [i for i, r in rows.items() if labels[i].can_apply and r.decision.status == "HIDDEN"]
    assert wrong == []


def test_hidden_evidence_is_verbatim(rows):
    for i, r in rows.items():
        if r.decision.status == "HIDDEN":
            parts = evidence_parts(r.decision.evidence)
            jd = _norm(load_jd(JOBS[i]))
            assert parts, f"{i}: HIDDEN without evidence"
            assert all(_norm(p) in jd for p in parts), f"{i}: evidence not in JD"


def test_no_api_key_needed():
    assert "GEMINI_API_KEY" not in os.environ
    assert re.search(r"\w", gate("arthrex-data-engineer-intern").reason)


def test_dedupe_keeps_different_titles_apart():
    a = JOBS["pg-data-engineer-instahyre"]
    b = a.model_copy(update={"id": "pg-swe", "title": "Software Engineer"})
    groups = dedupe([a, b])
    assert groups == {a.id: [], b.id: []}


def test_utf8_loading():
    """JDs contain ₹, en dashes and curly quotes; a cp1252 read would corrupt them and break evidence matching."""
    for job in JOBS.values():
        assert "�" not in load_jd(job) + job.title, job.id
    assert "–" in JOBS["scg-sde"].title
    assert "₹15,000/month" in load_jd(JOBS["mintoak-python-intern"])
    assert "0–3 years of software development experience" in load_jd(JOBS["scg-sde"])


def test_every_unsure_says_what_to_check(rows):
    from src.eval import has_specific_reason
    for i, r in rows.items():
        if r.decision.status == "UNSURE":
            assert has_specific_reason(r.decision), f"{i}: vague UNSURE reason"


def test_unverified_badge_microsoft(rows):
    r = rows["microsoft-indeed-sde"]
    assert len(r.unverified) == 2                 # low pay AND generic JD
    assert r.decision.status != "HIDDEN"          # badge only, never hides
    assert not rows["arthrex-data-engineer-intern"].unverified
    assert not rows["ibm-research-intern"].unverified   # Elip-summary JD: no badge
    assert [i for i, x in rows.items() if x.unverified] == ["microsoft-indeed-sde"]


def test_salesforce_experience_vs_grad_year_conflict():
    d = gate("salesforce-amts")
    assert d.status == "UNSURE"
    assert d.reason == "Header says 2–6 years, but the JD asks for 2027 graduates. Check before applying."
    assert len(evidence_parts(d.evidence)) == 2
