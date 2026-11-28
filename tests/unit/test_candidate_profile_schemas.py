"""Unit tests for candidate profile input validation (no database needed)."""

import pytest
from pydantic import ValidationError

from portfolio_ai.schemas.candidate_profile import CandidateProfileCreate


def test_sample_profile_is_valid(sample_profile_data: dict) -> None:
    profile = CandidateProfileCreate.model_validate(sample_profile_data)

    assert profile.full_name == "Jordan Sample"
    assert len(profile.projects) == 3


def test_whitespace_is_trimmed(sample_profile_data: dict) -> None:
    sample_profile_data["full_name"] = "  Jordan Sample  "

    profile = CandidateProfileCreate.model_validate(sample_profile_data)

    assert profile.full_name == "Jordan Sample"


def test_unknown_field_is_rejected(sample_profile_data: dict) -> None:
    """A typo'd key must fail loudly instead of being silently ignored."""
    sample_profile_data["education"][0]["institue"] = "Typo University"

    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        CandidateProfileCreate.model_validate(sample_profile_data)


def test_invalid_enum_value_is_rejected(sample_profile_data: dict) -> None:
    sample_profile_data["projects"][0]["context"] = "side_hustle"

    with pytest.raises(ValidationError, match="context"):
        CandidateProfileCreate.model_validate(sample_profile_data)


def test_duplicate_skill_names_are_rejected_case_insensitively(
    sample_profile_data: dict,
) -> None:
    sample_profile_data["skills"].append(
        {"name": "python", "category": "programming_language"}
    )

    with pytest.raises(ValidationError, match="duplicate skill"):
        CandidateProfileCreate.model_validate(sample_profile_data)


def test_project_referencing_unknown_skill_is_rejected(
    sample_profile_data: dict,
) -> None:
    sample_profile_data["projects"][0]["skills"].append("Kubernetes")

    with pytest.raises(ValidationError, match="unknown skills"):
        CandidateProfileCreate.model_validate(sample_profile_data)


def test_skill_references_are_case_insensitive(sample_profile_data: dict) -> None:
    sample_profile_data["projects"][0]["skills"] = ["PYTHON", "fastapi"]

    CandidateProfileCreate.model_validate(sample_profile_data)  # no error


def test_unknown_experience_ref_is_rejected(sample_profile_data: dict) -> None:
    sample_profile_data["projects"][1]["experience_ref"] = "no-such-experience"

    with pytest.raises(ValidationError, match="unknown experience_ref"):
        CandidateProfileCreate.model_validate(sample_profile_data)


def test_end_date_before_start_date_is_rejected(sample_profile_data: dict) -> None:
    sample_profile_data["experiences"][0]["end_date"] = "2020-01-01"

    with pytest.raises(ValidationError, match="is before start_date"):
        CandidateProfileCreate.model_validate(sample_profile_data)


def test_grade_above_scale_is_rejected(sample_profile_data: dict) -> None:
    sample_profile_data["education"][0]["grade"] = 11

    with pytest.raises(ValidationError, match="exceeds grade_scale"):
        CandidateProfileCreate.model_validate(sample_profile_data)


def test_grade_without_scale_is_rejected(sample_profile_data: dict) -> None:
    sample_profile_data["education"][0]["grade_scale"] = None

    with pytest.raises(ValidationError, match="grade_scale is required"):
        CandidateProfileCreate.model_validate(sample_profile_data)


def test_invalid_url_is_rejected(sample_profile_data: dict) -> None:
    sample_profile_data["github_url"] = "not a url"

    with pytest.raises(ValidationError, match="github_url"):
        CandidateProfileCreate.model_validate(sample_profile_data)
