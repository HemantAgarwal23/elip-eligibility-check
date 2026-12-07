"""Load and validate data/ (jobs, labels, profile, raw JDs)."""
from __future__ import annotations

import json
from pathlib import Path

from src.schema import Job, Label, Profile

DATA = Path(__file__).resolve().parent.parent / "data"


def load_profile() -> Profile:
    return Profile.model_validate_json((DATA / "profile.json").read_text(encoding="utf-8"))


def load_jobs() -> list[Job]:
    return [Job.model_validate(j) for j in json.loads((DATA / "jobs.json").read_text(encoding="utf-8"))]


def load_labels() -> dict[str, Label]:
    labels = [Label.model_validate(x) for x in json.loads((DATA / "labels.json").read_text(encoding="utf-8"))]
    return {x.id: x for x in labels}


def load_jd(job: Job) -> str:
    return (DATA / job.jd_file).read_text(encoding="utf-8")


def validate() -> list[str]:
    """Return a list of problems; empty list means data is consistent."""
    problems = []
    jobs, labels = load_jobs(), load_labels()
    load_profile()
    ids = [j.id for j in jobs]
    if len(ids) != len(set(ids)):
        problems.append("duplicate ids in jobs.json")
    for j in jobs:
        p = DATA / j.jd_file
        if not p.exists():
            problems.append(f"{j.id}: missing {j.jd_file}")
        elif not p.read_text(encoding="utf-8").strip():
            problems.append(f"{j.id}: empty {j.jd_file}")
        if p.stem != j.id:
            problems.append(f"{j.id}: jd_file name doesn't match id")
    if set(ids) != set(labels):
        problems.append(f"id mismatch jobs vs labels: {sorted(set(ids) ^ set(labels))}")
    for batch in {j.elip_batch for j in jobs}:
        ranks = sorted(j.elip_rank for j in jobs if j.elip_batch == batch)
        if ranks != list(range(1, len(ranks) + 1)):
            problems.append(f"batch {batch}: ranks not 1..N: {ranks}")
    extra = {p.stem for p in (DATA / "raw").glob("*.txt")} - set(ids)
    if extra:
        problems.append(f"raw files with no job: {sorted(extra)}")
    return problems


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    probs = validate()
    print("\n".join(probs) if probs else "data OK")
