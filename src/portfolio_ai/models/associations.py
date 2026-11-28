"""Link tables for many-to-many relationships with skills.

A project uses many skills and a skill appears in many projects, so neither
table can hold a single foreign key to the other. A link table stores one row
per (project, skill) pair instead.

- candidate_skills:  skills the candidate lists (their claim)
- project_skills:    skills used in a project (evidence)
- experience_skills: skills used in a role (evidence)

Each table's primary key is the pair of ids, which also prevents duplicate
links. The primary-key index serves lookups by its first column (e.g. "skills
of this project"); a separate index on skill_id serves the reverse lookup
("which projects used FastAPI?").

Deleting a candidate, project or experience removes its links (CASCADE).
Deleting a skill that is still linked anywhere is refused (RESTRICT), so
evidence can't disappear silently.
"""

from sqlalchemy import Column, ForeignKey, Table

from portfolio_ai.db.base import Base

candidate_skills = Table(
    "candidate_skills",
    Base.metadata,
    Column(
        "candidate_id",
        ForeignKey("candidates.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "skill_id",
        ForeignKey("skills.id", ondelete="RESTRICT"),
        primary_key=True,
        index=True,
    ),
)

project_skills = Table(
    "project_skills",
    Base.metadata,
    Column(
        "project_id",
        ForeignKey("projects.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "skill_id",
        ForeignKey("skills.id", ondelete="RESTRICT"),
        primary_key=True,
        index=True,
    ),
)

experience_skills = Table(
    "experience_skills",
    Base.metadata,
    Column(
        "experience_id",
        ForeignKey("experiences.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "skill_id",
        ForeignKey("skills.id", ondelete="RESTRICT"),
        primary_key=True,
        index=True,
    ),
)
