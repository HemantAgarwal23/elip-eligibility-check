"""Pydantic models for profile, jobs, extracted eligibility fields and gate decisions."""
from __future__ import annotations

from typing import Generic, Literal, TypeVar

from pydantic import BaseModel

T = TypeVar("T")
Confidence = Literal["high", "medium", "low"]


class Field(BaseModel, Generic[T]):
    value: T | None = None          # None = JD doesn't say
    confidence: Confidence = "low"
    evidence: str | None = None     # exact sentence copied from the JD, verbatim


class JobFields(BaseModel):
    grad_years_allowed: Field[list[int]]
    year_of_study_required: Field[Literal["penultimate", "final", "any_student", "graduated"]]
    degree_completed_required: Field[bool]
    min_experience_months: Field[int]
    max_experience_months: Field[int]
    employment_type: Field[Literal["internship", "full-time", "contract"]]
    locations: Field[list[str]]
    work_mode: Field[Literal["onsite", "remote", "hybrid"]]
    candidate_residency_required: Field[list[str]]   # e.g. "from Noida only" -> ["Noida"]
    stipend_or_salary: Field[str]


class Profile(BaseModel):
    name: str
    degree: str
    branch: str
    college: str
    education_start_year: int
    graduation_year: int
    degree_completed: bool
    experience_months: int
    location: str
    open_to_locations: list[str]
    open_to_types: list[str]
    available_from: str
    skills: list[str]


class Job(BaseModel):
    id: str
    title: str
    company: str
    location_raw: str
    source: str
    source_url: str
    posted_date: str | None = None
    elip_batch: str
    elip_rank: int
    elip_label: str
    status: Literal["open", "closed", "removed", "unknown"]
    status_note: str | None = None
    status_checked_on: str
    jd_file: str


class Label(BaseModel):
    id: str
    can_apply: bool
    reason: str = ""


class Decision(BaseModel):
    status: Literal["ELIGIBLE", "HIDDEN", "UNSURE"]
    reason: str
    evidence: str | None = None
    rule: str | None = None
