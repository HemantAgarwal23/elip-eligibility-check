# Elip eligibility check

A small demo of an **eligibility gate that runs before ranking**: given a candidate profile and a job description, it says `ELIGIBLE`, `HIDDEN` or `UNSURE`, gives a one-line reason, and quotes the exact JD sentence behind the decision.

**When the gate says ELIGIBLE, you can apply. When it's unsure, it tells you exactly what to check.**

![Try it: Google FDE intern is hidden, with the JD sentence that says why](docs/app_tryit.png)

**Live demo: https://elip-eligibility-check.streamlit.app/**

## 1. The problem

I audited my top 10 Elip job picks. On 27 Nov, **only 3 of 10 were jobs I could actually apply to.**

| # | Pick | Elip's label | Reality |
|---|---|---|---|
| 1 | Google: Forward Deployed Engineer Intern, 2027 (Bengaluru) | Good fit | Not eligible: requires penultimate-year students, I'm in final year |
| 2 | "Microsoft": Software Developer (Remote, via Indeed) | Strong fit | Looks fake: ₹3.75L/yr, "food provided", generic text |
| 3 | Google: Forward Deployed Engineer Internship (Bangalore) | Worth a look | Duplicate of #1 |
| 4 | Salesforce: Software Engineering AMTS (Bangalore) | Strong fit | Closed |
| 5 | Airbus: Cyber Security Data Intern (Bengaluru) | Good fit | Open, a stretch (Neo4j / knowledge graphs) |
| 6 | Accenture: S&C GN AI Data Science Associate (Bengaluru) | Fair fit | Listing taken down |
| 7 | Visa: Software Engineer Internship (Bangalore) | Good fit | Open, weak match (front-end/UX) |
| 8 | SCG: Software Developer Engineer (Mumbai) | Strong fit | Not eligible now: full-time, needs a completed degree |
| 9 | Arthrex India: Data Engineer Intern (Pune) | Strong fit | ✅ Genuinely good (LLMs, RAG, vector DBs) |
| 10 | yellow.ai: SDE Intern (Bangalore) | Strong fit | Closed |

That was 3/10 on 27 Nov; by 7 Dec most had closed, so against today's labels that batch is 1/10. A second batch of 10 picks (7 Dec) is 5/10.

Elip's chat agent, asked directly, correctly said I'm "probably not" eligible for #1. The knowledge exists; the ranking doesn't use it.

## 2. The idea

Check eligibility **before** ranking, and explain every job that gets hidden. Wrongly hiding a good job is worse than showing a bad one, so the gate only hides when the JD is explicit, and says `UNSURE` (with what to check) otherwise.

## 3. How it works

1. **Extract** ([src/extract.py](src/extract.py)): one Gemini call per JD returns eligibility fields (year of study, grad years, completed degree, experience, job type, location, candidate residency), each with a confidence and a verbatim evidence quote. Evidence that isn't literally in the JD is downgraded; a job title is never evidence.
2. **Gate** ([src/gate.py](src/gate.py)): plain Python, no LLM. A `high`-confidence mismatch hides the job, a `medium` one gives `UNSURE`, and `low`/missing is ignored.
3. **Dedupe** ([src/dedupe.py](src/dedupe.py)): same company + overlapping city + fuzzy-matched title gives one listing.
4. **Closed jobs** are a separate check (status checked by hand), so "not eligible" and "closed" never get mixed up.
5. **Eval** ([src/eval.py](src/eval.py)) compares Elip's list as shown against the list after the gate, using hand-labelled ground truth.

## 4. Results

20 Elip picks (2 batches of 10), labelled by hand on 7 Dec 2026. Extraction: `gemini-3.5-flash-lite`, prompt v3, temperature 0. (Full Gemini Flash was overloaded or out of free-tier quota on the day, so these numbers use Flash-Lite.)

| | 27 Nov batch | 7 Dec batch | Combined |
|---|---|---|---|
| Elip's picks, applyable | 1/10 | 5/10 | 6/20 |
| **Gate says ELIGIBLE: applyable** | **1/1** | **5/5** | **6/6** |
| Gate says UNSURE (shown with a reason) | 2 (0 applyable) | 1 (0 applyable) | 3 |
| Applyable among everything shown | 1/3 | 5/6 | 6/9 |
| Removed | 5 closed, 2 taken down | 2 closed, 1 duplicate, 1 hidden | |

- **False hides** (applyable but hidden): **0**.
- **HIDDEN precision:** 3/3. **HIDDEN recall:** 1/5 of the open, non-applyable jobs. Recall is low on purpose: the other open jobs I can't apply to come out `UNSURE` (or merged as duplicates), not hidden.
- Every `UNSURE` says what to check. For example SCG, Microsoft/Indeed and P&G all ask for a Bachelor's degree but also welcome new graduates. The gate shows both sentences and says *"Asks for a Bachelor's degree, but also welcomes new graduates. Check before applying."*
- Sources contradict themselves too: Salesforce's Instahyre header says *"2-6 Years"* while the JD says *"B.E./B.Tech graduating in 2027"*. The gate doesn't hide a role that was actually meant for me; it says *"Header says 2–6 years, but the JD asks for 2027 graduates. Check before applying."*
- Hidden jobs get a plain reason, e.g. Mintoak: *"Only for candidates from Noida; you're based in Bengaluru."*
- **Unverified listing badge:** a heuristic (big brand + job aggregator + pay far below that brand's range or a JD that never names the company/team). It is tested on one real example and fires on 1 of 20 jobs: the "Microsoft" SDE role on Indeed at ₹3.75L/yr. It never hides anything.

![My Elip picks: Elip's label next to the gate's decision](docs/app_picks.png)

## 5. Demo

https://elip-eligibility-check.streamlit.app/

- **Try it:** three example JDs load instantly; edit the profile (grad year, degree completed, location) to see the decision change. Pasting your own JD makes one live Gemini call.
- **My Elip picks:** all 20 jobs with Elip's label, the gate's decision and reason. Runs entirely from committed extractions ([data/extractions.json](data/extractions.json)), with no API calls.

Run locally:

```bash
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt   # or .venv/bin/pip
cp .env.example .env        # add GEMINI_API_KEY (only needed for new JDs)
python -m pytest            # runs offline, no API key needed
python -m src.eval          # prints the report above
streamlit run app.py
```

## 6. Limitations, honestly

- **No closed-job checks for LinkedIn/Indeed.** Both block automated access, so open/closed status was checked by hand. 9 of 20 picks were closed or removed by 7 Dec, which is the biggest single problem and isn't solved here.
- **Fake-job detection is one heuristic**, tested on one example.
- **Small test set:** 20 jobs, one candidate, labels by me. Some labels are judgement calls (marked `BORDERLINE` in [data/labels.json](data/labels.json)).
- **Extraction can misread unusual JDs.** That's why only high-confidence mismatches hide anything. One example: the model read "Students with Indian citizenship and residing in India" as a residency rule, which would have hidden an eligible job; the rule now only applies to cities.
- 3 JDs (Airbus, Accenture DS, IBM) are Elip's own job summaries because the source page is gone. IBM's status is unverified.
- Flash-Lite, not full Flash, produced these extractions.

## 7. Next steps

- Liveness checks for ATS sources that allow it (Workday, Greenhouse, Lever).
- A "this job is closed" signal from users.
- A bigger labelled set across more candidate profiles.

---
Job descriptions are copied from public listings for evaluation only; all rights belong to the respective companies. See [data/DATA_NOTES.md](data/DATA_NOTES.md).
