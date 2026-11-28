"""Load a candidate profile from a JSON file into the database.

Usage (from the project root):

    uv run python -m portfolio_ai.db.seed data/sample/candidate_profile.json
    uv run python -m portfolio_ai.db.seed data/private/candidate_profile.json --replace

The file is validated against ``CandidateProfileCreate`` before anything is
written, and the whole profile is inserted in a single transaction: either
everything is saved or nothing is.

If a candidate with the same full name already exists, the command stops,
unless ``--replace`` is given, in which case the existing profile is deleted
and re-created (in the same transaction).
"""

import argparse
import sys
from pathlib import Path

from pydantic import ValidationError

from portfolio_ai.db.session import get_session_factory
from portfolio_ai.repositories.candidate_profile import (
    create_candidate_profile,
    find_candidate_by_name,
)
from portfolio_ai.schemas.candidate_profile import CandidateProfileCreate


def load_profile_file(path: Path) -> CandidateProfileCreate:
    """Read and validate a profile JSON file."""
    return CandidateProfileCreate.model_validate_json(path.read_text(encoding="utf-8"))


def seed(path: Path, replace: bool) -> int:
    """Validate and insert the profile. Returns a process exit code."""
    try:
        profile = load_profile_file(path)
    except FileNotFoundError:
        print(f"error: file not found: {path}", file=sys.stderr)
        return 1
    except ValidationError as exc:
        print(f"error: {path} is not a valid profile:\n{exc}", file=sys.stderr)
        return 1

    with get_session_factory()() as session:
        existing = find_candidate_by_name(session, profile.full_name)
        if existing is not None:
            if not replace:
                print(
                    f"error: candidate {profile.full_name!r} already exists "
                    f"(id {existing.id}). Re-run with --replace to overwrite.",
                    file=sys.stderr,
                )
                return 1
            session.delete(existing)
            session.flush()

        candidate = create_candidate_profile(session, profile)
        session.commit()

        print(f"Seeded candidate {candidate.full_name!r} (id {candidate.id})")
        print(
            f"  {len(candidate.skills)} skills, {len(candidate.education)} education, "
            f"{len(candidate.experiences)} experiences, "
            f"{len(candidate.projects)} projects, "
            f"{len(candidate.certifications)} certifications, "
            f"{len(candidate.achievements)} achievements"
        )
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("path", type=Path, help="Path to a profile JSON file")
    parser.add_argument(
        "--replace",
        action="store_true",
        help="Delete and re-create the candidate if one with the same name exists",
    )
    args = parser.parse_args()
    sys.exit(seed(args.path, args.replace))


if __name__ == "__main__":
    main()
