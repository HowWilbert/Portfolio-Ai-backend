"""Achievements: awards, competitions, academic honours and publications."""

import uuid
from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import Date, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from portfolio_ai.db.base import Base
from portfolio_ai.models.enums import AchievementCategory, text_enum
from portfolio_ai.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from portfolio_ai.models.candidate import Candidate


class Achievement(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A single achievement or recognition."""

    __tablename__ = "achievements"

    candidate_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(300))
    category: Mapped[AchievementCategory] = mapped_column(
        text_enum(AchievementCategory, "achievement_category")
    )
    description: Mapped[str | None] = mapped_column(Text)
    achieved_on: Mapped[date | None] = mapped_column(Date)

    candidate: Mapped["Candidate"] = relationship(back_populates="achievements")
