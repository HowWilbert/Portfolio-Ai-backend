"""Shared catalogue of skills (e.g. Python, FastAPI, PostgreSQL)."""

from sqlalchemy import Index, String, func
from sqlalchemy.orm import Mapped, mapped_column

from portfolio_ai.db.base import Base
from portfolio_ai.models.enums import SkillCategory, text_enum
from portfolio_ai.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class Skill(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One row per distinct skill, shared by every candidate, project and role.

    Storing each skill once (normalisation) avoids "Python", "python" and
    "Python " becoming three different skills, and later lets job-description
    requirements be matched against one consistent list.
    """

    __tablename__ = "skills"

    name: Mapped[str] = mapped_column(String(100))
    category: Mapped[SkillCategory] = mapped_column(
        text_enum(SkillCategory, "skill_category")
    )

    def __repr__(self) -> str:
        return f"Skill(name={self.name!r}, category={self.category.value!r})"


# Case-insensitive uniqueness: "Python" and "python" can't both exist.
# A plain UNIQUE(name) would treat them as different values, so the unique
# index is built on lower(name) instead (a "functional" index).
Index("uq_skills_lower_name", func.lower(Skill.name), unique=True)
