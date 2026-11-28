"""Projects: academic, personal, internship, professional and others."""

import uuid
from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Date, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from portfolio_ai.db.base import Base
from portfolio_ai.models.associations import project_skills
from portfolio_ai.models.enums import ProjectContext, text_enum
from portfolio_ai.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from portfolio_ai.models.candidate import Candidate
    from portfolio_ai.models.experience import Experience
    from portfolio_ai.models.skill import Skill


class Project(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One project the candidate worked on.

    - ``context`` records the setting (personal, academic, internship ...), so
      a personal FastAPI project is never presented as professional work.
    - ``contribution`` records what the candidate personally did, as opposed
      to what the team or project as a whole achieved.
    - ``domain`` (e.g. "healthcare", "network security") supports questions
      like "any healthcare AI experience?".
    - ``experience_id`` optionally links a project to the role it was part of.
      If that experience is deleted the project is kept and the link cleared.
    """

    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint(
            "end_date IS NULL OR start_date IS NULL OR end_date >= start_date",
            name="end_after_start",
        ),
    )

    candidate_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), index=True
    )
    experience_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("experiences.id", ondelete="SET NULL"), index=True
    )
    title: Mapped[str] = mapped_column(String(300))
    context: Mapped[ProjectContext] = mapped_column(
        text_enum(ProjectContext, "project_context")
    )
    summary: Mapped[str | None] = mapped_column(String(500))
    description: Mapped[str | None] = mapped_column(Text)
    contribution: Mapped[str | None] = mapped_column(Text)
    domain: Mapped[str | None] = mapped_column(String(100))
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    repository_url: Mapped[str | None] = mapped_column(String(500))
    demo_url: Mapped[str | None] = mapped_column(String(500))

    candidate: Mapped["Candidate"] = relationship(back_populates="projects")
    experience: Mapped["Experience | None"] = relationship(back_populates="projects")
    # Evidence: skills used in this project.
    skills: Mapped[list["Skill"]] = relationship(
        secondary=project_skills, order_by="Skill.name"
    )
