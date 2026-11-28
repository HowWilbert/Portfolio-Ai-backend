# data/

Candidate profile data that can be loaded into the database with the seed
command:

```bash
uv run python -m portfolio_ai.db.seed data/sample/candidate_profile.json
```

| Folder | Committed to Git? | Contents |
|---|---|---|
| `sample/` | **Yes** | A **fictional** profile ("Jordan Sample") used for development and tests. Must never contain real personal data. |
| `private/` | **No** (git-ignored) | Real profiles and source documents (e.g. resumes). Stays on your machine only. |

The JSON format is defined by `CandidateProfileCreate` in
[src/portfolio_ai/schemas/candidate_profile.py](../src/portfolio_ai/schemas/candidate_profile.py)
and documented in [docs/04-database/DATA_DICTIONARY.md](../docs/04-database/DATA_DICTIONARY.md).

Before committing, always run `git status` and confirm nothing from
`private/` — and no real person's documents — is listed.
