"""Before/after report: Elip's picks as shown vs after gate + dedupe + closed-job removal."""
from __future__ import annotations

from dataclasses import dataclass

from src.data import load_jd, load_jobs, load_labels, load_profile
from src.dedupe import dedupe
from src.extract import extract
from src.flags import unverified_reasons
from src.gate import decide
from src.schema import Decision, Job


@dataclass
class Row:
    job: Job
    decision: Decision
    can_apply: bool
    label_reason: str
    duplicate_of: str | None
    excluded: str | None        # closed | removed | duplicate | hidden | None (= shown)
    model: str
    prompt_version: str
    unverified: list[str]       # 'unverified listing' badge reasons (never hides)

    @property
    def status_note(self) -> str:
        return "status unverified" if self.job.status == "unknown" else self.job.status


def evaluate(allow_api: bool = True) -> list[Row]:
    profile, labels, jobs = load_profile(), load_labels(), load_jobs()
    dup_of = {m: k for k, merged in dedupe(jobs).items() for m in merged}
    rows = []
    for job in jobs:
        jd = load_jd(job)
        fields, meta = extract(jd, job.id, job.title, allow_api=allow_api)
        flags = unverified_reasons(job.company, job.source, jd, fields.stipend_or_salary.value, fields.employment_type.value)
        d = decide(profile, fields, job.posted_date or job.status_checked_on, jd)
        if job.status in ("closed", "removed"):
            excluded = job.status
        elif job.id in dup_of:
            excluded = "duplicate"
        elif d.status == "HIDDEN":
            excluded = "hidden"
        else:
            excluded = None
        lab = labels[job.id]
        rows.append(Row(job, d, lab.can_apply, lab.reason, dup_of.get(job.id), excluded,
                        meta["model"], meta["prompt_version"], flags))
    return rows


def has_specific_reason(d: Decision) -> bool:
    """An UNSURE must name the rule it tripped and quote the JD, so the user knows what to check."""
    return bool(d.rule and d.evidence and d.reason and "Check before applying" in d.reason)


def _pct(a: int, b: int) -> str:
    return f"{a}/{b} = {a / b:.0%}" if b else "n/a (0 cases)"


def report(rows: list[Row]) -> str:
    out = []
    models = sorted({f"{r.model} (prompt {r.prompt_version})" for r in rows})
    out.append(f"Extraction model: {', '.join(models)}, temperature 0\n")
    batches = sorted({r.job.elip_batch for r in rows})
    for b in batches + ["combined"]:
        rs = [r for r in rows if b == "combined" or r.job.elip_batch == b]
        shown = [r for r in rs if r.excluded is None]
        why = {k: sum(r.excluded == k for r in rs) for k in ("closed", "removed", "duplicate", "hidden")}
        out.append(f"[{b}]")
        out.append(f"  Elip's picks (as shown)        : applyable {sum(r.can_apply for r in rs)}/{len(rs)}")
        elig = [r for r in shown if r.decision.status == "ELIGIBLE"]
        unsure = [r for r in shown if r.decision.status == "UNSURE"]
        out.append(f"  ELIGIBLE precision (headline)  : {_pct(sum(r.can_apply for r in elig), len(elig))} applyable")
        out.append(f"  UNSURE (shown with a check)    : {len(unsure)} shown, {sum(r.can_apply for r in unsure)} applyable")
        out.append(f"  Applyable among all shown      : {sum(r.can_apply for r in shown)}/{len(shown)}")
        out.append("  Removed                        : " + ", ".join(f"{v} {k}" for k, v in why.items()))
        unverified = [r.job.id for r in shown if r.job.status == "unknown"]
        if unverified:
            out.append(f"  Shown, status unverified       : {', '.join(unverified)}")
    hidden = [r for r in rows if r.decision.status == "HIDDEN"]
    gate_scope = [r for r in rows if not r.can_apply and r.job.status not in ("closed", "removed")]
    false_hides = [r for r in hidden if r.can_apply]
    out.append("")
    out.append(f"HIDDEN precision (hidden & truly not applyable)   : {_pct(sum(not r.can_apply for r in hidden), len(hidden))}")
    out.append(f"HIDDEN recall (non-applyable, not closed/removed) : {_pct(sum(r.decision.status == 'HIDDEN' for r in gate_scope), len(gate_scope))}")
    out.append(f"False hides (can_apply but HIDDEN)                : {len(false_hides)}")
    out.append(f"Closed / removed at source (excluded separately)  : "
               f"{sum(r.job.status == 'closed' for r in rows)} closed, {sum(r.job.status == 'removed' for r in rows)} removed")
    for r in false_hides:
        out.append(f"  WRONGLY HIDDEN {r.job.id}: {r.decision.reason}  [evidence: {r.decision.evidence}]")
    out.append("\nUnverified-listing badge (shown, never hidden):")
    for r in [r for r in rows if r.unverified]:
        out.append(f"  {r.job.id} via {r.job.source}: {'; '.join(r.unverified)}")
    out.append("\nUNSURE jobs (shown): what the user is told to check")
    for r in [r for r in rows if r.excluded is None and r.decision.status == "UNSURE"]:
        ok = "specific" if has_specific_reason(r.decision) else "GENERIC - FIX"
        out.append(f"  [{ok}] {r.job.id} ({'applyable' if r.can_apply else 'not applyable'}): {r.decision.reason}")
        out.append(f"      evidence: {r.decision.evidence}")
    out.append("\nPer job:")
    for r in sorted(rows, key=lambda r: (r.job.elip_batch, r.job.elip_rank)):
        out.append(f"  {r.job.elip_batch} #{r.job.elip_rank:<2} {r.job.id:30} {r.status_note:17} "
                   f"gate={r.decision.status:8} label={'apply' if r.can_apply else 'no':5} "
                   f"{'-> ' + r.excluded if r.excluded else 'SHOWN':12} {r.decision.reason}")
    return "\n".join(out)


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")   # Windows console defaults to cp1252
    print(report(evaluate()))
