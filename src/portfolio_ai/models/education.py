"""Education history: degrees, institutions and academic performance."""

import uuid
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Date, ForeignKey, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from portfolio_ai.db.base import Base
from portfolio_ai.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from portfolio_ai.models.candidate import Candidate


class Education(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One degree or programme.

    The grade is stored as numbers (e.g. grade=8.7, grade_scale=10,
    grade_label="CPI") rather than text like "8.7/10", so it can be validated
    and compared. Dates use the 1st of the month; end_date NULL = ongoing.
    """

    __tablename__ = "education"
    __table_args__ = (
        CheckConstraint(
            "end_date IS NULL OR start_date IS NULL OR end_date >= start_date",
            name="end_after_start",
        ),
        CheckConstraint(
            "grade_scale IS NULL OR grade_scale > 0", name="grade_scale_positive"
        ),
        CheckConstraint(
            "grade IS NULL OR (grade_scale IS NOT NULL "
            "AND grade >= 0 AND grade <= grade_scale)",
            name="grade_within_scale",
        ),
    )

    candidate_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), index=True
    )
    institution: Mapped[str] = mapped_column(String(300))
    degree: Mapped[str] = mapped_column(String(200))
    field_of_study: Mapped[str | None] = mapped_column(String(200))
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    grade: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    grade_scale: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    grade_label: Mapped[str | None] = mapped_column(String(50))
    description: Mapped[str | None] = mapped_column(Text)

    candidate: Mapped["Candidate"] = relationship(back_populates="education")
