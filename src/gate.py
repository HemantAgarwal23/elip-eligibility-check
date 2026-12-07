"""Profile + extracted fields -> ELIGIBLE / HIDDEN / UNSURE. Pure Python, no LLM calls.

Only `high` confidence mismatches hide a job; `medium` gives UNSURE; `low`/null is ignored.
Wrongly hiding a good job is worse than showing a bad one.
"""
from __future__ import annotations

import re
from datetime import date

from src.dedupe import norm_city
from src.extract import EVIDENCE_SEP, evidence_parts
from src.schema import Decision, Field, JobFields, Profile

REGIONS = {"delhi ncr": {"delhi", "noida", "greater noida", "gurugram", "ghaziabad", "faridabad"}}
# Profile has no country/citizenship field, so country-level residency ("residing in India") isn't checked.
COUNTRIES = {"india", "usa", "united states", "uk", "united kingdom", "singapore", "uae", "canada", "germany"}
_NEW_GRADS = re.compile(r"\b(new|fresh|recent)\s+grad", re.I)


def year_of_study(grad_year: int, as_of: date, degree_completed: bool = False) -> str:
    """Indian academic year starts ~Aug: grad 2027 is 'final' from Aug 2026 to Jul 2027."""
    if degree_completed:
        return "graduated"
    academic_year_end = as_of.year + 1 if as_of.month >= 8 else as_of.year
    left = grad_year - academic_year_end
    return {0: "final", 1: "penultimate"}.get(left, "graduated" if left < 0 else "earlier")


def _places(names: list[str]) -> set[str]:
    out = set()
    for n in names:
        c = norm_city(n)
        out |= REGIONS.get(c, {c})
    return out


def _check(name: str, f: Field, mismatch: bool, reason: str):
    """A mismatch on a high-confidence field hides; medium makes it UNSURE; low is ignored."""
    if f.value is None or not mismatch or f.confidence == "low":
        return None
    status = "HIDDEN" if f.confidence == "high" else "UNSURE"
    return Decision(status=status, reason=reason, evidence=f.evidence, rule=name)


def _years(mn: int | None, mx: int | None) -> str:
    fmt = lambda m: f"{m // 12}" if m % 12 == 0 else f"{m / 12:.1f}"   # noqa: E731
    if mn is None:
        return "some years"
    return f"{fmt(mn)}–{fmt(mx)} years" if mx is not None and mx > mn else f"{fmt(mn)}+ years"


def _in_header(evidence: str | None, jd: str, n: int = 3) -> bool:
    head = " ".join([ln for ln in jd.splitlines() if ln.strip()][:n])
    return bool(evidence) and all(p.strip() in head for p in evidence_parts(evidence))


def decide(profile: Profile, fields: JobFields, posted_date: date | str, jd: str | None = None) -> Decision:
    """jd (optional) only refines wording, e.g. whether a conflicting line comes from the listing header."""
    as_of = date.fromisoformat(posted_date) if isinstance(posted_date, str) else posted_date
    g = profile.graduation_year
    you = year_of_study(g, as_of, profile.degree_completed)
    f = fields
    results = []

    req = f.year_of_study_required.value
    mismatch = {"penultimate": you != "penultimate", "final": you != "final",
                "any_student": you == "graduated", "graduated": you != "graduated"}.get(req, False)
    results.append(_check("year_of_study", f.year_of_study_required, mismatch,
                          f"Needs {req}-year students; you graduate in {g} ({you} year)." if req != "graduated"
                          else f"Only for graduates; you graduate in {g}."))

    years = f.grad_years_allowed.value or []
    results.append(_check("grad_year", f.grad_years_allowed, bool(years) and g not in years,
                          f"Only for the {'/'.join(map(str, years))} batch; you graduate in {g}."))

    d = f.degree_completed_required
    parts = evidence_parts(d.evidence)
    if d.confidence == "medium" and any(_NEW_GRADS.search(p) for p in parts):
        what = "a Bachelor's degree" if any("bachelor" in p.lower() for p in parts) else "a completed degree"
        degree_reason = f"Asks for {what}, but also welcomes new graduates. Check before applying."
    elif d.confidence == "medium":
        degree_reason = f"May need a completed degree; you graduate in {g}. Check before applying."
    else:
        degree_reason = f"Needs a completed degree; you graduate in {g}."
    results.append(_check("degree_completed", d, d.value is True and not profile.degree_completed, degree_reason))

    mn, mx = f.min_experience_months.value, f.max_experience_months.value
    exp_mismatch = mn is not None and mn > profile.experience_months + 6
    # The same listing may also target your graduating batch (Salesforce: "2-6 Years" header vs "graduating in 2027").
    gy, ys = f.grad_years_allowed, f.year_of_study_required
    if gy.confidence != "low" and g in (gy.value or []):
        target = gy
    elif ys.confidence != "low" and ys.value in ("final", "any_student") and you != "graduated":
        target = ys
    else:
        target = None
    if exp_mismatch and target and f.min_experience_months.confidence != "low":
        where = "Header" if jd and _in_header(f.min_experience_months.evidence, jd) else "One line"
        who = f"{g} graduates" if target is gy else "students"
        results.append(Decision(status="UNSURE", rule="experience",
                                reason=f"{where} says {_years(mn, mx)}, but the JD asks for {who}. Check before applying.",
                                evidence=EVIDENCE_SEP.join(x for x in (f.min_experience_months.evidence, target.evidence) if x)))
    else:
        results.append(_check("experience", f.min_experience_months, exp_mismatch,
                              f"Needs {_years(mn, mx)} of experience; you have {profile.experience_months} months."))

    res = f.candidate_residency_required.value or []
    results.append(_check("residency", f.candidate_residency_required,
                          bool(_places(res) - COUNTRIES) and not (_places([profile.location]) & _places(res)),
                          f"Only for candidates from {' / '.join(res)}; you're based in {profile.location}."))

    locs = f.locations.value or []
    onsite = f.work_mode.value == "onsite"
    rank = {"high": 2, "medium": 1, "low": 0}
    loc_field = min(f.work_mode, f.locations, key=lambda x: rank[x.confidence])   # weaker of the two decides
    results.append(_check("location", loc_field, onsite and bool(locs) and not (_places(locs) & _places(profile.open_to_locations)),
                          f"Onsite in {', '.join(locs)}, outside your preferred locations."))

    et = f.employment_type.value
    results.append(_check("employment_type", f.employment_type, et is not None and et not in profile.open_to_types,
                          f"{str(et).capitalize()} role; you're looking for {' / '.join(profile.open_to_types)}."))

    results = [r for r in results if r]
    for status in ("HIDDEN", "UNSURE"):
        hit = next((r for r in results if r.status == status), None)
        if hit:
            if status == "UNSURE" and "Check before applying" not in hit.reason:
                hit.reason += " Not certain from the JD. Check before applying."
            return hit
    return Decision(status="ELIGIBLE", reason="No eligibility blockers found in the JD.", rule=None)

