"""Experience: internships, jobs, academic roles, leadership and volunteering."""

import uuid
from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Date, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from portfolio_ai.db.base import Base
from portfolio_ai.models.associations import experience_skills
from portfolio_ai.models.enums import ExperienceType, text_enum
from portfolio_ai.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from portfolio_ai.models.candidate import Candidate
    from portfolio_ai.models.project import Project
    from portfolio_ai.models.skill import Skill


class Experience(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One role at one organisation.

    All experience kinds share this shape; ``experience_type`` is what lets
    the AI distinguish an internship from full-time employment or a club
    leadership role. Dates use the 1st of the month; end_date NULL = ongoing.
    """

    __tablename__ = "experiences"
    __table_args__ = (
        CheckConstraint(
            "end_date IS NULL OR end_date >= start_date", name="end_after_start"
        ),
    )

    candidate_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), index=True
    )
    experience_type: Mapped[ExperienceType] = mapped_column(
        text_enum(ExperienceType, "experience_type")
    )
    organization: Mapped[str] = mapped_column(String(300))
    role: Mapped[str] = mapped_column(String(200))
    location: Mapped[str | None] = mapped_column(String(200))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    description: Mapped[str | None] = mapped_column(Text)

    candidate: Mapped["Candidate"] = relationship(back_populates="experiences")
    # Evidence: skills used in this role.
    skills: Mapped[list["Skill"]] = relationship(
        secondary=experience_skills, order_by="Skill.name"
    )
    # Projects carried out as part of this role (optional link from Project).
    projects: Mapped[list["Project"]] = relationship(
        back_populates="experience", passive_deletes=True
    )
