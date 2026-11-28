"""Integration tests for the candidate profile tables, relationships and rules.

Constraint tests deliberately insert bad rows with raw SQL, bypassing Pydantic,
to prove the *database itself* enforces each rule.
"""

import uuid

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from portfolio_ai.models import (
    Candidate,
    Education,
    Experience,
    Project,
    Skill,
    candidate_skills,
    project_skills,
)
from portfolio_ai.models.enums import ExperienceType, ProjectContext
from portfolio_ai.repositories.candidate_profile import (
    create_candidate_profile,
    get_candidate_profile,
)
from portfolio_ai.schemas.candidate_profile import (
    CandidateProfileCreate,
    CandidateProfileRead,
)


@pytest.fixture
def candidate(db_session: Session, sample_profile: CandidateProfileCreate) -> Candidate:
    """The sample profile, inserted into the test database."""
    return create_candidate_profile(db_session, sample_profile)


def count(session: Session, model_or_table) -> int:
    return session.scalar(select(func.count()).select_from(model_or_table))


# ---------------------------------------------------------------------------
# Creating and loading a profile
# ---------------------------------------------------------------------------
def test_profile_round_trip(db_session: Session, candidate: Candidate) -> None:
    db_session.expunge_all()  # forget cached objects: force a real reload

    loaded = get_candidate_profile(db_session, candidate.id)

    assert loaded is not None
    assert loaded.full_name == "Jordan Sample"
    assert len(loaded.skills) == 11
    assert len(loaded.education) == 2
    assert len(loaded.experiences) == 2
    assert len(loaded.projects) == 3
    assert len(loaded.certifications) == 1
    assert len(loaded.achievements) == 1


def test_get_profile_returns_none_for_unknown_id(db_session: Session) -> None:
    assert get_candidate_profile(db_session, uuid.uuid4()) is None


def test_ids_are_uuid_v7(candidate: Candidate) -> None:
    assert candidate.id.version == 7


def test_project_is_linked_to_its_experience(candidate: Candidate) -> None:
    dashboard = next(p for p in candidate.projects if p.title.startswith("Patient"))

    assert dashboard.experience is not None
    assert dashboard.experience.organization == "Acme Health Analytics"
    assert dashboard.experience.experience_type is ExperienceType.INTERNSHIP


def test_skill_evidence_preserves_context(candidate: Candidate) -> None:
    """FastAPI appears only in a personal project, so the profile must not
    support a claim of professional FastAPI experience (handoff 7.3)."""
    contexts = {
        project.context
        for project in candidate.projects
        if any(skill.name == "FastAPI" for skill in project.skills)
    }
    experience_types = {
        experience.experience_type
        for experience in candidate.experiences
        if any(skill.name == "FastAPI" for skill in experience.skills)
    }

    assert contexts == {ProjectContext.PERSONAL}
    assert experience_types == set()


def test_read_schema_serialises_full_profile(
    db_session: Session, candidate: Candidate
) -> None:
    loaded = get_candidate_profile(db_session, candidate.id)

    profile = CandidateProfileRead.model_validate(loaded)
    as_json = profile.model_dump(mode="json")

    assert as_json["education"][0]["grade_label"] == "CPI"
    assert {s["name"] for s in as_json["projects"][0]["skills"]}


# ---------------------------------------------------------------------------
# Skills catalogue
# ---------------------------------------------------------------------------
def test_existing_skills_are_reused(
    db_session: Session, candidate: Candidate, sample_profile_data: dict
) -> None:
    """A second candidate listing "python" reuses the existing "Python" row."""
    sample_profile_data["full_name"] = "Second Candidate"
    sample_profile_data["skills"][0]["name"] = "python"
    skills_before = count(db_session, Skill)

    create_candidate_profile(
        db_session, CandidateProfileCreate.model_validate(sample_profile_data)
    )

    assert count(db_session, Skill) == skills_before


def test_skill_names_are_unique_case_insensitively(
    db_session: Session, candidate: Candidate
) -> None:
    db_session.add(Skill(name="pYtHoN", category="programming_language"))

    with pytest.raises(IntegrityError, match="uq_skills_lower_name"):
        db_session.flush()


# ---------------------------------------------------------------------------
# CHECK constraints (enforced by PostgreSQL, bypassing Pydantic)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("sql", "constraint"),
    [
        (
            "INSERT INTO education (candidate_id, institution, degree, start_date, "
            "end_date) VALUES (:cid, 'X', 'Y', '2024-01-01', '2023-01-01')",
            "ck_education_end_after_start",
        ),
        (
            "INSERT INTO education (candidate_id, institution, degree, grade, "
            "grade_scale) VALUES (:cid, 'X', 'Y', 11, 10)",
            "ck_education_grade_within_scale",
        ),
        (
            "INSERT INTO education (candidate_id, institution, degree, grade) "
            "VALUES (:cid, 'X', 'Y', 8)",
            "ck_education_grade_within_scale",
        ),
        (
            "INSERT INTO experiences (candidate_id, experience_type, organization, "
            "role, start_date) VALUES (:cid, 'astronaut', 'X', 'Y', '2024-01-01')",
            "ck_experiences_experience_type",
        ),
        (
            "INSERT INTO projects (candidate_id, title, context) "
            "VALUES (:cid, 'X', 'side_hustle')",
            "ck_projects_project_context",
        ),
        (
            "INSERT INTO certifications (candidate_id, name, issuer, issue_date, "
            "expiry_date) VALUES (:cid, 'X', 'Y', '2024-01-01', '2023-01-01')",
            "ck_certifications_expiry_after_issue",
        ),
    ],
)
def test_database_rejects_invalid_rows(
    db_session: Session, candidate: Candidate, sql: str, constraint: str
) -> None:
    with pytest.raises(IntegrityError, match=constraint):
        db_session.execute(text(sql), {"cid": candidate.id})


# ---------------------------------------------------------------------------
# Delete behaviour (foreign key ON DELETE rules)
# ---------------------------------------------------------------------------
def test_deleting_candidate_cascades_but_keeps_skills(
    db_session: Session, candidate: Candidate
) -> None:
    skills_before = count(db_session, Skill)

    db_session.delete(candidate)
    db_session.flush()

    assert count(db_session, Candidate) == 0
    assert count(db_session, Education) == 0
    assert count(db_session, Experience) == 0
    assert count(db_session, Project) == 0
    assert count(db_session, candidate_skills) == 0
    assert count(db_session, project_skills) == 0
    assert count(db_session, Skill) == skills_before  # shared catalogue survives


def test_deleting_experience_unlinks_but_keeps_project(
    db_session: Session, candidate: Candidate
) -> None:
    dashboard = next(p for p in candidate.projects if p.title.startswith("Patient"))
    experience_id = dashboard.experience_id
    assert experience_id is not None

    db_session.execute(
        text("DELETE FROM experiences WHERE id = :id"), {"id": experience_id}
    )

    remaining = db_session.execute(
        text("SELECT experience_id FROM projects WHERE id = :id"), {"id": dashboard.id}
    ).one()
    assert remaining.experience_id is None  # ON DELETE SET NULL


def test_deleting_a_skill_in_use_is_refused(
    db_session: Session, candidate: Candidate
) -> None:
    """Evidence must not disappear silently (ON DELETE RESTRICT)."""
    python = next(s for s in candidate.skills if s.name == "Python")

    with pytest.raises(IntegrityError, match="fk_"):
        db_session.execute(text("DELETE FROM skills WHERE id = :id"), {"id": python.id})
