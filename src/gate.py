"""Profile + extracted fields -> ELIGIBLE / HIDDEN / UNSURE. Pure Python, no LLM calls.

Only `high` confidence mismatches hide a job; `medium` gives UNSURE; `low`/null is ignored.
Wrongly hiding a good job is worse than showing a bad one.
"""
from __future__ import annotations

import re
from datetime import date

from src.dedupe import norm_city
from src.extract import evidence_parts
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


def decide(profile: Profile, fields: JobFields, posted_date: date | str) -> Decision:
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

    mn = f.min_experience_months.value
    results.append(_check("experience", f.min_experience_months,
                          mn is not None and mn > profile.experience_months + 6,
                          f"Needs {mn}+ months of experience; you have {profile.experience_months}."))

    res = f.candidate_residency_required.value or []
    results.append(_check("residency", f.candidate_residency_required,
                          bool(_places(res) - COUNTRIES) and not (_places([profile.location]) & _places(res)),
                          f'Only for candidates "from {" / ".join(res)} only"; you\'re based in {profile.location}.'))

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

