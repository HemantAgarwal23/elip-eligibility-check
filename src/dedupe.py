"""Merge duplicate job listings (same company + overlapping city + near-identical title)."""
from __future__ import annotations

import re

from rapidfuzz import fuzz

from src.schema import Job

CITY_ALIASES = {"bangalore": "bengaluru", "gurgaon": "gurugram", "bombay": "mumbai", "new delhi": "delhi"}
CITY_SUFFIXES = re.compile(r"\((onsite|on-site|remote|hybrid)\)|\b(metropolitan region|area)\b", re.I)


def norm_city(name: str) -> str:
    c = CITY_SUFFIXES.sub("", name).strip(" ,·").lower()
    c = re.sub(r"\s+", " ", c)
    return CITY_ALIASES.get(c, c)


def cities(location_raw: str) -> set[str]:
    return {norm_city(p) for p in re.split(r"[,/·;]| or ", location_raw) if p.strip()} - {""}


def norm_company(name: str) -> str:
    c = re.sub(r"\(formerly[^)]*\)", "", name, flags=re.I).lower().replace("&", " and ")
    c = re.sub(r"\b(inc|ltd|pvt|private|limited|llc|corp|corporation)\b\.?", "", c)
    return re.sub(r"[^a-z0-9]+", " ", c).strip()


def norm_title(title: str) -> str:
    t = re.sub(r"\binternship\b", "intern", title.lower())
    t = re.sub(r"\b(?:19|20)\d{2}\b", " ", t)             # standalone years: "Intern, 2027"
    return re.sub(r"[^\w]+", " ", t).strip()


def title_similarity(a: str, b: str) -> float:
    return fuzz.token_set_ratio(norm_title(a), norm_title(b))


def is_duplicate(a: Job, b: Job) -> bool:
    return (norm_company(a.company) == norm_company(b.company)
            and bool(cities(a.location_raw) & cities(b.location_raw))
            and title_similarity(a.title, b.title) >= 85)


def dedupe(jobs: list[Job]) -> dict[str, list[str]]:
    """Return {kept_id: merged_ids}. The kept job has the better (lower) elip_rank; ties go to the earlier batch."""
    kept: dict[str, list[str]] = {}
    by_id = {j.id: j for j in jobs}
    for job in sorted(jobs, key=lambda j: (j.elip_rank, j.elip_batch)):
        match = next((k for k in kept if is_duplicate(by_id[k], job)), None)
        if match:
            kept[match].append(job.id)
        else:
            kept[job.id] = []
    return kept
