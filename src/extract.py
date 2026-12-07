"""JD text -> structured eligibility fields (one Gemini call per JD, cached)."""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

from src.schema import JobFields

MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
FALLBACK_MODEL = os.environ.get("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite")  # used if MODEL is overloaded
PROMPT_VERSION = "v3"
EVIDENCE_SEP = " | "   # separates the (max 2) verbatim evidence lines
ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".cache"
SNAPSHOT = ROOT / "data" / "extractions.json"   # committed copy of cached extractions (tests, deployed app)

PROMPT = """You extract eligibility requirements from a job description (JD) for a job-matching system.
Return JSON matching the schema. Every field has: value, confidence (high|medium|low), evidence.

Rules:
- evidence: copy ONE sentence or line from the JD verbatim, character for character. Never paraphrase,
  never fix typos or brackets. If value is null, evidence is null.
  Exception: when the JD contradicts itself on a field (e.g. "Bachelor's degree in CS" required, but
  "new graduates are welcome"), copy BOTH lines verbatim, joined by " | ". Never more than 2 lines.
- If the JD does not mention something, set value to null. Do not guess.
- Never use the job title as evidence, and never use a generic sentence that doesn't actually state the
  requirement (e.g. "WSP is seeking an AI Engineer..."). If that is all you have, the value is null.
- Ignore boilerplate: EEO statements, "about the company", benefits, culture text.
- confidence: high = stated explicitly and unambiguously; medium = implied or hedged; low = weak signal.

Field notes:
- grad_years_allowed: graduation years / batches accepted, only when the JD ties the year to graduation
  ("2026/2027 batch", "Class of 2027", "graduating in 2027") -> [2026, 2027]. A year in the job title
  (e.g. "Intern, 2027", "Summer 2027") is the internship period, not a graduation year -> null.
- year_of_study_required: "penultimate" | "final" | "any_student" | "graduated".
  "penultimate year" -> penultimate. Only set if the JD states it.
- degree_completed_required: does the candidate need to have FINISHED a degree before joining?
  true: a full-time role listing "Bachelor's degree in ..." as a qualification, or "graduates only".
  "New/fresh/recent graduates welcome" still means true (they have completed the degree) - but confidence medium,
  and the evidence is both lines: the degree line | the "graduates welcome" line.
  confidence high only if the JD explicitly says graduates only / degree must be completed.
  If the JD ALSO welcomes final-year or current students, confidence must be medium.
  false: the JD is for current students ("currently pursuing", internships for students).
- min/max_experience_months: "0-2 years" -> 0 / 24; "freshers welcome" -> min 0.
- employment_type: "internship" | "full-time" | "contract".
- locations: where the JOB is located (office cities), normalized city names.
- work_mode: "onsite" | "remote" | "hybrid".
- candidate_residency_required: ONLY when the JD restricts who may apply by where the CANDIDATE lives or is from,
  e.g. "candidates from Noida only", "must be based in Pune", "local candidates only". The job's own office
  location is NOT a residency requirement -> put that in locations, and leave this null.
- stipend_or_salary: as written, e.g. "₹22,000/month".

JD:
<<<
{jd}
>>>"""

_WELCOMES_STUDENTS = re.compile(
    r"(new|recent|fresh)\s+grad\w*[^.\n]{0,40}welcome|freshers?|final[- ]year|current(ly)?\s+(pursuing|enrolled)|students?\s+(are\s+)?welcome",
    re.I,
)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def evidence_parts(evidence: str | None) -> list[str]:
    return [p for p in (evidence or "").split(EVIDENCE_SEP) if p.strip()]


def _first_line(jd: str) -> str:
    return next((ln for ln in jd.splitlines() if ln.strip()), "")


def validate_fields(fields: JobFields, jd: str, title: str | None = None) -> JobFields:
    """Post-call checks: null title-only evidence, downgrade non-verbatim evidence, cap degree confidence."""
    jd_n = _norm(jd)
    titles = {_norm(t).lower() for t in (title, _first_line(jd)) if t}
    for name in JobFields.model_fields:
        f = getattr(fields, name)
        if f.value is None:
            continue
        parts = evidence_parts(f.evidence)
        if parts and all(_norm(p).lower() in titles for p in parts):
            setattr(fields, name, type(f)(value=None, confidence="low", evidence=None))   # title is not evidence
        elif not parts:
            if f.confidence == "high":
                f.confidence = "medium"      # can't hide anything without evidence
        elif any(_norm(p) not in jd_n for p in parts) or len(parts) > 2:
            f.confidence = "low"
    d = fields.degree_completed_required
    if d.value is True and d.confidence == "high" and _WELCOMES_STUDENTS.search(jd):
        d.confidence = "medium"
    return fields


_CLIENT = None


def _client():
    global _CLIENT
    if _CLIENT is not None:
        return _CLIENT
    from google import genai
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        try:
            import streamlit as st
            key = st.secrets["GEMINI_API_KEY"]
        except Exception:
            pass
    if not key:
        raise RuntimeError("GEMINI_API_KEY not set (.env or Streamlit secrets)")
    from google.genai import types
    _CLIENT = genai.Client(api_key=key, http_options=types.HttpOptions(timeout=90_000))
    return _CLIENT


def _call_gemini(jd: str) -> tuple[JobFields, str]:
    import time

    from google.genai import errors, types
    config = types.GenerateContentConfig(
        response_mime_type="application/json",
        response_json_schema=JobFields.model_json_schema(),
        temperature=0,
    )
    last = None
    plan = [(MODEL, 2)] + ([(FALLBACK_MODEL, 6)] if FALLBACK_MODEL else [])   # GEMINI_FALLBACK_MODEL="" = Flash only
    for model, tries in plan:
        for i in range(tries):
            try:
                resp = _client().models.generate_content(model=model, contents=PROMPT.format(jd=jd), config=config)
                return JobFields.model_validate_json(resp.text), model
            except errors.APIError as e:   # 503 overloaded / 504 deadline / 429 rate limit: back off, then fall back
                if e.code not in (429, 500, 503, 504):
                    raise
                last = e
                if e.code == 429 and "per day" in str(e).lower():
                    break                      # daily quota gone: go straight to the fallback model
                time.sleep(min(5 * 2 ** i, 60))
    raise RuntimeError(f"Gemini unavailable: {last}")


def _load_snapshot() -> dict:
    return json.loads(SNAPSHOT.read_text(encoding="utf-8")) if SNAPSHOT.exists() else {}


class NotCached(LookupError):
    """Raised when allow_api=False and the JD has no cached extraction."""


def extract(jd: str, cache_id: str | None = None, title: str | None = None,
            allow_api: bool = True) -> tuple[JobFields, dict]:
    """Extract fields for a JD -> (fields, meta{model, prompt_version}).
    Looks in .cache/, then data/extractions.json (by id, or by JD hash), then calls Gemini (if allow_api).
    Entries are keyed by a hash of prompt version + JD text, so a changed JD or prompt is re-extracted."""
    key = hashlib.sha256(f"{PROMPT_VERSION}|{jd}".encode()).hexdigest()
    path = CACHE / f"{cache_id or key[:16]}.json"
    snap = _load_snapshot()
    candidates = [json.loads(path.read_text(encoding="utf-8")) if path.exists() else None,
                  snap.get(cache_id or ""), *snap.values()]
    entry = next((e for e in candidates if e and e.get("key") == key), None)
    if entry is None:
        if not allow_api:
            raise NotCached(cache_id or key[:16])
        raw, model = _call_gemini(jd)
        entry = {"key": key, "model": model, "prompt_version": PROMPT_VERSION, "fields": raw.model_dump()}
        CACHE.mkdir(exist_ok=True)
        path.write_text(json.dumps(entry, indent=2, ensure_ascii=False), encoding="utf-8")
    fields = validate_fields(JobFields.model_validate(entry["fields"]), jd, title)
    return fields, {"model": entry["model"], "prompt_version": entry["prompt_version"]}


def write_snapshot() -> None:
    """Copy current .cache entries for all jobs into data/extractions.json (committed)."""
    from src.data import load_jobs
    snap = {}
    for job in load_jobs():
        p = CACHE / f"{job.id}.json"
        if p.exists():
            snap[job.id] = json.loads(p.read_text(encoding="utf-8"))
    SNAPSHOT.write_text(json.dumps(snap, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {len(snap)} extractions to {SNAPSHOT.relative_to(ROOT)}")


if __name__ == "__main__":
    import sys

    from dotenv import load_dotenv

    from src.data import load_jd, load_jobs
    load_dotenv(ROOT / ".env", encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")   # Windows console defaults to cp1252
    if "--snapshot" in sys.argv:
        write_snapshot()
        sys.exit()
    want = set(sys.argv[1:])
    for job in load_jobs():
        if not want or job.id in want:
            fields, meta = extract(load_jd(job), job.id, job.title)
            print(f"=== {job.id}  ({meta['model']}, prompt {meta['prompt_version']})")
            print(fields.model_dump_json(indent=2))
