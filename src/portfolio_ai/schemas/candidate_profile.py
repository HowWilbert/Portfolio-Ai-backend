"""Pydantic schemas for the candidate profile: how data enters and leaves.

These are deliberately separate from the SQLAlchemy models (how data is
*stored*). For example, ``*Create`` schemas have no ``id`` (the database
assigns it) and reference skills by name, while ``*Read`` schemas include ids
and nested objects.

Layout per entity:
- ``XFields``  - the shared fields
- ``XCreate``  - input: XFields + strict validation (unknown keys rejected)
- ``XRead``    - output: XFields + id, built from ORM objects

All profile schemas live in this one module because, at the API boundary,
they describe a single thing: a candidate profile.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    UrlConstraints,
    model_validator,
)

from portfolio_ai.models.enums import (
    AchievementCategory,
    ExperienceType,
    ProjectContext,
    SkillCategory,
)

# ---------------------------------------------------------------------------
# Reusable field types (lengths mirror the database columns)
# ---------------------------------------------------------------------------
ShortText = Annotated[str, Field(min_length=1, max_length=100)]
Name = Annotated[str, Field(min_length=1, max_length=200)]
Title = Annotated[str, Field(min_length=1, max_length=300)]
LongText = Annotated[str, Field(min_length=1, max_length=20_000)]
Url = Annotated[HttpUrl, UrlConstraints(max_length=500)]
Email = Annotated[str, Field(max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")]
Grade = Annotated[Decimal, Field(ge=0, max_digits=5, decimal_places=2)]


class InputSchema(BaseModel):
    """Base for input: trims whitespace and rejects unknown fields.

    Rejecting unknown fields catches typos such as "institue" instead of
    silently dropping the value.
    """

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class OutputSchema(BaseModel):
    """Base for output: can be built directly from SQLAlchemy objects."""

    model_config = ConfigDict(from_attributes=True)


def _ensure_date_order(
    start: date | None, end: date | None, start_name: str, end_name: str
) -> None:
    if start is not None and end is not None and end < start:
        raise ValueError(f"{end_name} ({end}) is before {start_name} ({start})")


# ---------------------------------------------------------------------------
# Skills
# ---------------------------------------------------------------------------
class SkillFields(BaseModel):
    name: ShortText
    category: SkillCategory


class SkillCreate(SkillFields, InputSchema):
    pass


class SkillRead(SkillFields, OutputSchema):
    id: uuid.UUID


# ---------------------------------------------------------------------------
# Education
# ---------------------------------------------------------------------------
class EducationFields(BaseModel):
    institution: Title
    degree: Name
    field_of_study: Name | None = None
    start_date: date | None = None
    end_date: date | None = Field(default=None, description="Empty = ongoing")
    grade: Grade | None = Field(default=None, description="e.g. 8.7")
    grade_scale: Grade | None = Field(default=None, gt=0, description="e.g. 10")
    grade_label: Annotated[str, Field(max_length=50)] | None = Field(
        default=None, description='e.g. "CPI", "CGPA", "Percentage"'
    )
    description: LongText | None = None


class EducationCreate(EducationFields, InputSchema):
    @model_validator(mode="after")
    def _validate(self) -> Self:
        _ensure_date_order(self.start_date, self.end_date, "start_date", "end_date")
        if self.grade is not None:
            if self.grade_scale is None:
                raise ValueError("grade_scale is required when grade is given")
            if self.grade > self.grade_scale:
                raise ValueError(
                    f"grade ({self.grade}) exceeds grade_scale ({self.grade_scale})"
                )
        return self


class EducationRead(EducationFields, OutputSchema):
    id: uuid.UUID


# ---------------------------------------------------------------------------
# Experience
# ---------------------------------------------------------------------------
class ExperienceFields(BaseModel):
    experience_type: ExperienceType
    organization: Title
    role: Name
    location: Name | None = None
    start_date: date
    end_date: date | None = Field(default=None, description="Empty = ongoing")
    description: LongText | None = None


class ExperienceCreate(ExperienceFields, InputSchema):
    ref: ShortText | None = Field(
        default=None,
        description=(
            "Local key so a project in the same payload can link to this "
            "experience (projects[].experience_ref). Not stored."
        ),
    )
    skills: list[ShortText] = Field(
        default_factory=list, description="Names of skills used in this role"
    )

    @model_validator(mode="after")
    def _validate(self) -> Self:
        _ensure_date_order(self.start_date, self.end_date, "start_date", "end_date")
        return self


class ExperienceRead(ExperienceFields, OutputSchema):
    id: uuid.UUID
    skills: list[SkillRead]


# ---------------------------------------------------------------------------
# Projects
# ---------------------------------------------------------------------------
class ProjectFields(BaseModel):
    title: Title
    context: ProjectContext
    summary: Annotated[str, Field(min_length=1, max_length=500)] | None = None
    description: LongText | None = None
    contribution: LongText | None = Field(
        default=None, description="What the candidate personally did"
    )
    domain: ShortText | None = Field(
        default=None, description='e.g. "healthcare", "network security"'
    )
    start_date: date | None = None
    end_date: date | None = None
    repository_url: Url | None = None
    demo_url: Url | None = None


class ProjectCreate(ProjectFields, InputSchema):
    experience_ref: ShortText | None = Field(
        default=None, description="ref of the experience this project was part of"
    )
    skills: list[ShortText] = Field(
        default_factory=list, description="Names of skills used in this project"
    )

    @model_validator(mode="after")
    def _validate(self) -> Self:
        _ensure_date_order(self.start_date, self.end_date, "start_date", "end_date")
        return self


class ProjectRead(ProjectFields, OutputSchema):
    id: uuid.UUID
    experience_id: uuid.UUID | None
    skills: list[SkillRead]


# ---------------------------------------------------------------------------
# Certifications
# ---------------------------------------------------------------------------
class CertificationFields(BaseModel):
    name: Title
    issuer: Name
    issue_date: date | None = None
    expiry_date: date | None = Field(default=None, description="Empty = no expiry")
    credential_id: Name | None = None
    credential_url: Url | None = None


class CertificationCreate(CertificationFields, InputSchema):
    @model_validator(mode="after")
    def _validate(self) -> Self:
        _ensure_date_order(
            self.issue_date, self.expiry_date, "issue_date", "expiry_date"
        )
        return self


class CertificationRead(CertificationFields, OutputSchema):
    id: uuid.UUID


# ---------------------------------------------------------------------------
# Achievements
# ---------------------------------------------------------------------------
class AchievementFields(BaseModel):
    title: Title
    category: AchievementCategory
    description: LongText | None = None
    achieved_on: date | None = None


class AchievementCreate(AchievementFields, InputSchema):
    pass


class AchievementRead(AchievementFields, OutputSchema):
    id: uuid.UUID


# ---------------------------------------------------------------------------
# Candidate profile (the whole aggregate)
# ---------------------------------------------------------------------------
class CandidateFields(BaseModel):
    full_name: Name
    headline: Title | None = None
    summary: LongText | None = None
    email: Email | None = None
    phone: Annotated[str, Field(max_length=50)] | None = None
    location: Name | None = None
    linkedin_url: Url | None = None
    github_url: Url | None = None
    portfolio_url: Url | None = None


class CandidateProfileCreate(CandidateFields, InputSchema):
    """A complete profile to insert, e.g. from a seed file.

    ``skills`` is the candidate's full skill list; every skill is linked to the
    candidate. Experiences and projects reference these skills by name
    (case-insensitive), which makes those links the *evidence* for a skill.
    """

    skills: list[SkillCreate] = Field(default_factory=list)
    education: list[EducationCreate] = Field(default_factory=list)
    experiences: list[ExperienceCreate] = Field(default_factory=list)
    projects: list[ProjectCreate] = Field(default_factory=list)
    certifications: list[CertificationCreate] = Field(default_factory=list)
    achievements: list[AchievementCreate] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_references(self) -> Self:
        # 1. Skill names must be unique, ignoring case.
        known_skills: set[str] = set()
        for skill in self.skills:
            key = skill.name.lower()
            if key in known_skills:
                raise ValueError(f"duplicate skill {skill.name!r} (case-insensitive)")
            known_skills.add(key)

        # 2. Every skill referenced as evidence must be in the skill list,
        #    so it has a category.
        def check_skills(owner: str, names: list[str]) -> None:
            missing = [name for name in names if name.lower() not in known_skills]
            if missing:
                raise ValueError(f"{owner} references unknown skills: {missing}")

        for experience in self.experiences:
            check_skills(f"experience {experience.organization!r}", experience.skills)
        for project in self.projects:
            check_skills(f"project {project.title!r}", project.skills)

        # 3. Experience refs must be unique; project links must point to one.
        refs = [e.ref for e in self.experiences if e.ref is not None]
        if len(refs) != len(set(refs)):
            raise ValueError("experience refs must be unique")
        for project in self.projects:
            if (
                project.experience_ref is not None
                and project.experience_ref not in refs
            ):
                raise ValueError(
                    f"project {project.title!r} references unknown "
                    f"experience_ref {project.experience_ref!r}"
                )
        return self


class CandidateProfileRead(CandidateFields, OutputSchema):
    """A complete profile with every related record, as returned by the API."""

    id: uuid.UUID
    created_at: datetime
    updated_at: datetime
    skills: list[SkillRead]
    education: list[EducationRead]
    experiences: list[ExperienceRead]
    projects: list[ProjectRead]
    certifications: list[CertificationRead]
    achievements: list[AchievementRead]
