"""'Unverified listing' heuristic. Shows a badge, never hides. Tested on one real example (Microsoft via Indeed)."""
from __future__ import annotations

import re

BADGE = "Unverified listing: check it's on the company's own careers page"

BIG_BRANDS = {"google", "microsoft", "amazon", "apple", "meta", "netflix", "adobe", "salesforce", "oracle",
              "ibm", "intel", "nvidia", "uber", "flipkart", "walmart", "goldman sachs", "jpmorgan", "visa"}
AGGREGATORS = {"indeed", "naukri", "foundit", "monster", "shine", "glassdoor", "timesjobs", "apna", "workindia"}
# Rough yearly-pay floors (INR) for a big brand; real offers are far above these.
PAY_FLOOR = {"full-time": 1_000_000, "internship": 300_000}   # ₹10L/yr; ₹25k/month


def annual_inr(pay: str | None) -> float | None:
    """'From ₹3,75,000 a year' -> 375000; '₹3.75 LPA' -> 375000; '₹22,000/month' -> 264000."""
    if not pay or "₹" not in pay and "inr" not in pay.lower() and "lpa" not in pay.lower():
        return None
    m = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*(l\b|lakh|lpa|lac)?", pay.lower().replace("₹", " "))
    if not m:
        return None
    n = float(m.group(1).replace(",", ""))
    if m.group(2):
        n *= 100_000
    if re.search(r"month|/mo\b|p\.?m\.?\b", pay.lower()):
        n *= 12
    return n


def is_elip_summary(jd: str) -> bool:
    """3 JDs are Elip's job-card summary (source page gone/unreadable); the file header says so."""
    return "job summary as shown on elip" in jd.lower()


def unverified_reasons(company: str, source: str, jd: str, pay: str | None, employment_type: str | None) -> list[str]:
    """Empty list = no badge. Needs: big brand AND aggregator source AND (pay far below floor OR generic JD)."""
    if is_elip_summary(jd):
        return []      # Elip's own rewrite, not the real listing: "generic" would be an artefact of data collection
    brand = next((b for b in BIG_BRANDS if re.search(rf"\b{b}\b", company.lower())), None)
    if not brand or source.lower() not in AGGREGATORS:
        return []
    reasons = []
    pay_yr = annual_inr(pay or next(iter(re.findall(r"[^\n]*₹[^\n]*", jd)), None))
    floor = PAY_FLOOR.get(employment_type or "full-time", PAY_FLOOR["full-time"])
    if pay_yr is not None and pay_yr < floor:
        reasons.append(f"pay ₹{pay_yr:,.0f}/yr is far below what {company} usually pays")
    body = "\n".join(ln for ln in jd.splitlines()[3:])     # skip the title/company/location header
    if not re.search(rf"\b{brand}\b", body.lower()):
        reasons.append(f"the description never mentions {company}, a team or a product")
    return reasons
