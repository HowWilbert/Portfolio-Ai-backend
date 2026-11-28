"""SQLAlchemy models: how data is stored in the database.

Importing this package imports every model, which registers all tables on
``Base.metadata``. Alembic (alembic/env.py) relies on this to see the full
schema when autogenerating migrations.
"""

from portfolio_ai.models.achievement import Achievement
from portfolio_ai.models.associations import (
    candidate_skills,
    experience_skills,
    project_skills,
)
from portfolio_ai.models.candidate import Candidate
from portfolio_ai.models.certification import Certification
from portfolio_ai.models.document import Document, DocumentChunk
from portfolio_ai.models.education import Education
from portfolio_ai.models.experience import Experience
from portfolio_ai.models.project import Project
from portfolio_ai.models.skill import Skill

__all__ = [
    "Achievement",
    "Candidate",
    "Certification",
    "Document",
    "DocumentChunk",
    "Education",
    "Experience",
    "Project",
    "Skill",
    "candidate_skills",
    "experience_skills",
    "project_skills",
]
