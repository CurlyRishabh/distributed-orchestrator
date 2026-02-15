"""
Pydantic schemas for resume ATS pipeline (parse + screen).
Used with Gemini structured output (response_mime_type=application/json, response_schema=...).
"""
from typing import Optional

from pydantic import BaseModel, Field


class ExperienceEntry(BaseModel):
    """Single work experience entry extracted from a resume."""
    title: Optional[str] = None
    company: Optional[str] = None
    duration: Optional[str] = None
    description: Optional[str] = None


class EducationEntry(BaseModel):
    """Single education entry extracted from a resume."""
    degree: Optional[str] = None
    institution: Optional[str] = None
    year: Optional[str] = None


class ResumeATSParseResult(BaseModel):
    """Structured ATS-friendly data extracted from a resume (Gemini parse output)."""
    full_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    summary: Optional[str] = None
    skills: list[str] = Field(default_factory=list)
    experience: list[ExperienceEntry] = Field(default_factory=list)
    education: list[EducationEntry] = Field(default_factory=list)


class ScreeningResult(BaseModel):
    """Screening result: score, pass/fail, reason (Gemini screen output)."""
    score: int = Field(ge=1, le=10, description="Fit score from 1 to 10")
    passed: bool = Field(description="True if score >= 6")
    reason: str = Field(description="Short explanation (2-3 sentences)")
