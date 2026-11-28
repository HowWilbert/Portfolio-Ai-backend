"""The candidate: root of the structured professional profile."""

from typing import TYPE_CHECKING

from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from portfolio_ai.db.base import Base
from portfolio_ai.models.associations import candidate_skills
from portfolio_ai.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

# Imported only for type checkers, avoiding circular imports at runtime.
# SQLAlchemy resolves the string names in relationship() lazily.
if TYPE_CHECKING:
    from portfolio_ai.models.achievement import Achievement
    from portfolio_ai.models.certification import Certification
    from portfolio_ai.models.document import Document
    from portfolio_ai.models.education import Education
    from portfolio_ai.models.experience import Experience
    from portfolio_ai.models.project import Project
    from portfolio_ai.models.skill import Skill


class Candidate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A candidate whose profile recruiters can explore.

    The MVP has one candidate, but every profile table references
    ``candidate_id`` so multi-candidate support needs no redesign.
    """

    __tablename__ = "candidates"

    full_name: Mapped[str] = mapped_column(String(200))
    headline: Mapped[str | None] = mapped_column(String(300))
    summary: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(50))
    location: Mapped[str | None] = mapped_column(String(200))
    linkedin_url: Mapped[str | None] = mapped_column(String(500))
    github_url: Mapped[str | None] = mapped_column(String(500))
    portfolio_url: Mapped[str | None] = mapped_column(String(500))

    # One-to-many relationships. cascade="all, delete-orphan": saving or
    # deleting a candidate does the same to its rows; removing an item from
    # the list deletes it. passive_deletes=True lets PostgreSQL's
    # ON DELETE CASCADE do the deleting instead of loading every row first.
    education: Mapped[list["Education"]] = relationship(
        back_populates="candidate",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Education.start_date.desc()",
    )
    experiences: Mapped[list["Experience"]] = relationship(
        back_populates="candidate",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Experience.start_date.desc()",
    )
    projects: Mapped[list["Project"]] = relationship(
        back_populates="candidate",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Project.start_date.desc()",
    )
    certifications: Mapped[list["Certification"]] = relationship(
        back_populates="candidate",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Certification.issue_date.desc()",
    )
    achievements: Mapped[list["Achievement"]] = relationship(
        back_populates="candidate",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Achievement.achieved_on.desc()",
    )

    # Many-to-many through the candidate_skills link table.
    skills: Mapped[list["Skill"]] = relationship(
        secondary=candidate_skills, order_by="Skill.name"
    )

    # Ingested documents (Milestone 6). Deleting a candidate deletes them.
    documents: Mapped[list["Document"]] = relationship(
        back_populates="candidate",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Document.created_at",
    )

    def __repr__(self) -> str:
        return f"Candidate(id={self.id!r}, full_name={self.full_name!r})"
