"""Database access for the candidate profile.

Repositories are the only layer that builds database queries. They never
commit: the caller (a service, or the seed command) decides when a unit of
work is complete and commits it, so several repository calls can succeed or
fail together in one transaction. See ADR-0002.
"""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from portfolio_ai.models import (
    Achievement,
    Candidate,
    Certification,
    Education,
    Experience,
    Project,
    Skill,
)
from portfolio_ai.schemas.candidate_profile import CandidateProfileCreate, SkillCreate


def _url(value: object | None) -> str | None:
    """Pydantic URL objects are stored as plain text."""
    return str(value) if value is not None else None


def get_or_create_skills(
    session: Session, skills: list[SkillCreate]
) -> dict[str, Skill]:
    """Return a Skill row for each requested skill, creating missing ones.

    Skills are a shared catalogue: if "Python" already exists (e.g. from
    another candidate) it is reused, matched case-insensitively. An existing
    skill keeps its original category and spelling.

    Returns a mapping of lower-cased name -> Skill.
    """
    wanted = {skill.name.lower(): skill for skill in skills}
    if not wanted:
        return {}

    existing = session.scalars(
        select(Skill).where(func.lower(Skill.name).in_(wanted.keys()))
    ).all()
    by_name = {skill.name.lower(): skill for skill in existing}

    for key, skill in wanted.items():
        if key not in by_name:
            new_skill = Skill(name=skill.name, category=skill.category)
            session.add(new_skill)
            by_name[key] = new_skill

    return by_name


def create_candidate_profile(
    session: Session, data: CandidateProfileCreate
) -> Candidate:
    """Insert a complete candidate profile from validated input.

    The data has already passed CandidateProfileCreate validation, so every
    referenced skill and experience_ref is known to exist. Adding the
    candidate to the session also adds everything attached to it (relationship
    cascade); ``flush`` sends the INSERTs so ids are assigned. Nothing is
    committed here.
    """
    skills = get_or_create_skills(session, data.skills)

    candidate = Candidate(
        full_name=data.full_name,
        headline=data.headline,
        summary=data.summary,
        email=data.email,
        phone=data.phone,
        location=data.location,
        linkedin_url=_url(data.linkedin_url),
        github_url=_url(data.github_url),
        portfolio_url=_url(data.portfolio_url),
        skills=list(skills.values()),
    )

    candidate.education = [Education(**item.model_dump()) for item in data.education]

    experiences_by_ref: dict[str, Experience] = {}
    for item in data.experiences:
        experience = Experience(
            **item.model_dump(exclude={"ref", "skills"}),
            skills=[skills[name.lower()] for name in item.skills],
        )
        candidate.experiences.append(experience)
        if item.ref is not None:
            experiences_by_ref[item.ref] = experience

    for item in data.projects:
        project = Project(
            **item.model_dump(
                exclude={"experience_ref", "skills", "repository_url", "demo_url"}
            ),
            repository_url=_url(item.repository_url),
            demo_url=_url(item.demo_url),
            skills=[skills[name.lower()] for name in item.skills],
            experience=(
                experiences_by_ref[item.experience_ref]
                if item.experience_ref is not None
                else None
            ),
        )
        candidate.projects.append(project)

    candidate.certifications = [
        Certification(
            **item.model_dump(exclude={"credential_url"}),
            credential_url=_url(item.credential_url),
        )
        for item in data.certifications
    ]
    candidate.achievements = [
        Achievement(**item.model_dump()) for item in data.achievements
    ]

    session.add(candidate)
    session.flush()
    return candidate


def get_candidate_profile(
    session: Session, candidate_id: uuid.UUID
) -> Candidate | None:
    """Load a candidate with every profile relationship, or None if not found.

    ``selectinload`` fetches each relationship with one extra
    ``SELECT ... WHERE id IN (...)`` query, so loading a full profile costs a
    fixed number of queries no matter how many projects or skills it has
    (avoiding the "N+1 queries" problem of loading each item's skills
    separately).
    """
    statement = (
        select(Candidate)
        .where(Candidate.id == candidate_id)
        .options(
            selectinload(Candidate.skills),
            selectinload(Candidate.education),
            selectinload(Candidate.experiences).selectinload(Experience.skills),
            selectinload(Candidate.projects).selectinload(Project.skills),
            selectinload(Candidate.certifications),
            selectinload(Candidate.achievements),
        )
    )
    return session.scalars(statement).one_or_none()


def find_candidate_by_name(session: Session, full_name: str) -> Candidate | None:
    """Find a candidate by exact full name (case-insensitive)."""
    return session.scalars(
        select(Candidate).where(func.lower(Candidate.full_name) == full_name.lower())
    ).first()
