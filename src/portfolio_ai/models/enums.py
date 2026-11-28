"""Fixed sets of allowed values used by the candidate profile.

These enums are shared by the SQLAlchemy models (database) and the Pydantic
schemas (API), so both layers accept exactly the same values.

Storage: values are stored as plain text with a CHECK constraint, not as a
native PostgreSQL ENUM type. Native enums can't have values removed or renamed
without rebuilding the type; a CHECK constraint can be changed by an ordinary
migration. See ADR-0003.
"""

from enum import StrEnum

from sqlalchemy import Enum


class ExperienceType(StrEnum):
    """Kind of experience. Lets the AI keep e.g. internships and full-time
    employment distinct (handoff section 7.3)."""

    INTERNSHIP = "internship"
    FULL_TIME = "full_time"
    PART_TIME = "part_time"
    FREELANCE = "freelance"
    ACADEMIC = "academic"  # e.g. research assistant, teaching assistant
    LEADERSHIP = "leadership"  # e.g. club or society roles
    VOLUNTEER = "volunteer"


class ProjectContext(StrEnum):
    """Setting a project was done in. A personal FastAPI project must never be
    described as professional FastAPI work (handoff section 7.3)."""

    ACADEMIC = "academic"
    PERSONAL = "personal"
    INTERNSHIP = "internship"
    PROFESSIONAL = "professional"
    HACKATHON = "hackathon"
    OPEN_SOURCE = "open_source"


class SkillCategory(StrEnum):
    PROGRAMMING_LANGUAGE = "programming_language"
    FRAMEWORK = "framework"
    LIBRARY = "library"
    DATABASE = "database"
    CLOUD = "cloud"
    DEVOPS = "devops"
    TOOL = "tool"
    AI_ML = "ai_ml"
    CONCEPT = "concept"
    SOFT_SKILL = "soft_skill"


class AchievementCategory(StrEnum):
    AWARD = "award"
    COMPETITION = "competition"
    ACADEMIC = "academic"
    PUBLICATION = "publication"
    OTHER = "other"


class DocumentType(StrEnum):
    """What an ingested document is. Lets answers cite "from the resume" and
    lets retrieval filter by kind of document."""

    RESUME = "resume"
    PROJECT_REPORT = "project_report"
    CERTIFICATE = "certificate"
    TRANSCRIPT = "transcript"
    OTHER = "other"


def text_enum(enum_class: type[StrEnum], name: str) -> Enum:
    """SQLAlchemy column type: store a StrEnum as text guarded by a CHECK.

    ``name`` becomes part of the CHECK constraint's name
    (e.g. ``ck_experiences_experience_type``).
    """
    return Enum(
        enum_class,
        name=name,
        native_enum=False,  # VARCHAR, not a PostgreSQL ENUM type
        create_constraint=True,  # add CHECK (column IN (...allowed values...))
        length=32,
        # Store the enum's *value* ("full_time"), not its name ("FULL_TIME").
        values_callable=lambda members: [member.value for member in members],
        validate_strings=True,
    )
