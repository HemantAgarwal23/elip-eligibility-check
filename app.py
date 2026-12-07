"""Streamlit demo: eligibility gate that runs before ranking."""
from __future__ import annotations

import html
import logging
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from src.data import load_jd, load_jobs, load_profile
from src.eval import evaluate
from src.extract import evidence_parts, extract
from src.flags import BADGE
from src.gate import decide

ROOT = Path(__file__).resolve().parent
if (ROOT / ".env").exists():
    load_dotenv(ROOT / ".env", encoding="utf-8")

st.set_page_config(page_title="Elip Eligibility Check", layout="wide")
st.title("Eligibility check before ranking")
st.caption("Hides jobs you can't actually apply to, and quotes the JD sentence that says so. "
           "When it isn't sure, it tells you what to check.")

JOBS = {j.id: j for j in load_jobs()}
EXAMPLES = {"Google: Forward Deployed Engineer Intern, 2027": "google-fde-intern-2027",
            "SCG: Software Developer Engineer": "scg-sde",
            "Arthrex India: Data Engineer Intern": "arthrex-data-engineer-intern"}
PASTE = "Paste your own JD"
STYLE = {"ELIGIBLE": st.success, "HIDDEN": st.error, "UNSURE": st.warning}


def highlight(jd: str, evidence: str | None) -> str:
    out = html.escape(jd)
    for part in evidence_parts(evidence):
        p = html.escape(part.strip())
        out = out.replace(p, f"<mark>{p}</mark>")
    return f"<div style='white-space:pre-wrap;font-size:0.9rem;line-height:1.5'>{out}</div>"


def live_extract(jd: str):
    return extract(jd)     # extract() caches to .cache/<hash>.json, so reruns are instant (no st.cache_data: not picklable)


@st.cache_data(show_spinner=False)
def picks():
    return evaluate(allow_api=False)      # runs entirely from data/extractions.json


tab_try, tab_picks = st.tabs(["Try it", "My Elip picks"])

with tab_try:
    left, right = st.columns([3, 2], gap="large")
    profile = load_profile()
    with left:
        choice = st.selectbox("Job description", list(EXAMPLES) + [PASTE])
        job = JOBS.get(EXAMPLES.get(choice, ""))
        jd = st.text_area("JD text", value=load_jd(job) if job else "", height=320, key=f"jd-{choice}",
                          placeholder="Paste a job description here")
    with right:
        st.markdown("**Your profile**")
        grad = st.number_input("Graduation year", 2020, 2035, profile.graduation_year)
        done = st.checkbox("Degree completed", profile.degree_completed)
        loc = st.text_input("Where you live", profile.location)
        as_of = st.date_input("Job posted on", date.fromisoformat(job.posted_date or job.status_checked_on)
                              if job else date.today())
        st.caption(f"Open to: {', '.join(profile.open_to_locations)} · {' / '.join(profile.open_to_types)}")

    if jd.strip():
        fields = meta = None
        try:   # examples and any previously extracted JD load from cache, no API call
            fields, meta = extract(jd, job.id if job else None, job.title if job else None, allow_api=False)
        except LookupError:
            if st.session_state.get("live_jd") == jd or st.button("Check eligibility (live extraction)", type="primary"):
                try:
                    with st.spinner("Reading the JD (first time takes ~25s)…"):
                        fields, meta = live_extract(jd)
                    st.session_state["live_jd"] = jd
                except Exception as e:
                    logging.getLogger("app").warning("live extraction failed: %s: %s", type(e).__name__, str(e)[:300])
                    st.warning("Live extraction is busy, try one of the examples.")
        if fields is not None:
            p = profile.model_copy(update={"graduation_year": int(grad), "degree_completed": done, "location": loc})
            d = decide(p, fields, as_of, jd)
            STYLE[d.status](f"### {d.status}\n{d.reason}")
            if d.evidence:
                st.markdown("**Evidence from the JD**")
                for part in evidence_parts(d.evidence):
                    st.markdown(f"> {part}")
            with st.expander("Highlighted JD"):
                st.markdown(highlight(jd, d.evidence), unsafe_allow_html=True)
            with st.expander("Extracted fields"):
                st.json(fields.model_dump())
            st.caption(f"Extraction: {meta['model']} · prompt {meta['prompt_version']}")

with tab_picks:
    rows = picks()
    batches = sorted({r.job.elip_batch for r in rows})
    short = lambda iso: date.fromisoformat(iso).strftime("%d %b").lstrip("0")   # noqa: E731  "2026-11-27" -> "27 Nov"
    cols = st.columns(len(batches))
    for col, b in zip(cols, batches):
        rs = [r for r in rows if r.job.elip_batch == b]
        elig = [r for r in rs if r.excluded is None and r.decision.status == "ELIGIBLE"]
        unsure = [r for r in rs if r.excluded is None and r.decision.status == "UNSURE"]
        col.metric(f"{short(b)}: Elip's picks applyable", f"{sum(r.can_apply for r in rs)}/{len(rs)}")
        col.metric("Gate says ELIGIBLE: applyable", f"{sum(r.can_apply for r in elig)}/{len(elig)}",
                   help="When the gate says ELIGIBLE, you can apply.")
        col.caption(f"Plus {len(unsure)} UNSURE shown with a reason to check.")
    st.caption("In the original audit (27 Nov), 3/10 picks were applyable. By 7 Dec most had closed.")

    df = pd.DataFrame([{
        "Job": f"{r.job.company}: {r.job.title}",
        "Gate": r.decision.status,
        "Reason": r.decision.reason,
        "Flag": "⚠ Unverified listing" if r.unverified else "",
        "Elip label": r.job.elip_label,
        "Status": r.status_note,
        "Shown?": f"no ({r.excluded})" if r.excluded else "shown",
        "Can apply (label)": "yes" if r.can_apply else "no",
        "Batch": short(r.job.elip_batch), "#": r.job.elip_rank,
    } for r in sorted(rows, key=lambda r: (r.job.elip_batch, r.job.elip_rank))])
    st.dataframe(df, hide_index=True, width="stretch", height=35 * (len(df) + 1) + 3,
                 column_config={"Job": st.column_config.TextColumn(width=300),
                                "Gate": st.column_config.TextColumn(width=80),
                                "Reason": st.column_config.TextColumn(width=560),
                                "Flag": st.column_config.TextColumn(width=165, help=BADGE),
                                "Batch": st.column_config.TextColumn(width=60)})
    st.caption(f"⚠ Unverified listing = {BADGE.split(': ', 1)[1]}. A heuristic: never hides a job.")
    st.caption(f"Extraction: {rows[0].model} · prompt {rows[0].prompt_version}, temperature 0. "
               "Closed/removed status checked by hand on 7 Dec 2026.")
