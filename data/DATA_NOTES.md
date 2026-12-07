# Data notes

Collected 7 Dec 2026 from my own Elip account. 20 jobs in 2 batches of 10 Elip picks.

## Files
- `raw/<id>.txt`: job description text copied from the original source
- `jobs.json`: metadata (source link, Elip's rank and label, open/closed status checked by hand)
- `labels.json`: can I apply today? (ground truth for the eval)
- `profile.json`: my profile

## Things worth knowing
- **Status changes fast.** On 27 Nov, 3 of batch 1 were closed or removed. By 7 Dec, 9 of 10 were. The 7 Dec batch already included one job (GE HealthCare) that was closed on the day Elip showed it.
- **Duplicates in both batches:** the Google FDE role (Bengaluru vs Bangalore), and P&G Data Engineer (Procter and Gamble vs Procter & Gamble, Mumbai vs Mumbai Metropolitan Region). Each pair got different fit labels.
- **Eligible but closed:** Salesforce AMTS and Bank of America Apprentice both explicitly want the Class of 2027 (me), and both are closed.
- **Hard eligibility cases:**
  - Google FDE: "penultimate academic year"
  - SCG: "Bachelor's degree" + "new graduates are welcome" for a full-time role
  - Mintoak: "are from Noida only"
  - GE HealthCare: only for "partner colleges"
- **Elip's summaries used as JD text** (source gone or unreadable): Airbus, Accenture DS Associate, IBM.
- **Source quirks:** Accenture's title includes "Copy 01". IBM's link is a Naukri apply endpoint, not a job page.
- Elip showed a bot check after this, so collection stopped at 20 jobs.

## Rights
Job descriptions are copied from public listings for evaluation only; all rights belong to the respective companies. Source links are in jobs.json.
