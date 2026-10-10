# Reproducibility Specification

> **As-built note (2026-10-10):** the shipped architecture is FastAPI + DuckDB + vanilla ES-module JavaScript without Node/npm (AGENTS.md rule 9). Where this document describes React, Parquet, `uv` or `pnpm`, ADR-0006 supersedes it.


## Goal

A technically competent reviewer should be able to clone the public repository, obtain the official allowed data, run documented commands and recreate the headline tables/figures/dashboard without proprietary software.

## Environment lock

Commit:

- `pyproject.toml`;
- Python lockfile (`uv.lock` or equivalent);
- `.python-version`;
- frontend `package.json` + lockfile;
- `.env.example` with no secrets.

## Data reproducibility

Do not commit competition data. Provide:

- official source instructions;
- expected filenames;
- supported match IDs;
- checksum verification where official manifest provides hashes;
- local data manifest generator.

## Determinism

Record:

- random seed;
- package versions;
- Git commit;
- data hashes;
- metric config hash;
- pipeline version.

Algorithms should be deterministic where practical. If parallelism/non-determinism remains, document it.

## Clean-room command sequence

Target:

```bash
git clone <repo>
cd defensive-twin
uv sync --frozen
pnpm --dir web install --frozen-lockfile

# obtain SkillCorner data following official instructions
uv run defensive-twin data verify
uv run defensive-twin build --match 1925299
uv run defensive-twin build --match 1996435
uv run pytest
pnpm --dir web test
uv run defensive-twin serve
```

Exact commands may evolve, but the release documentation must contain one canonical path.

## Reproduction manifest

Every headline result exports:

```json
{
  "git_commit": "...",
  "pipeline_version": "...",
  "metric_version": "...",
  "experiment_id": "...",
  "match_ids": [1925299, 1996435],
  "data_hashes": {"...": "sha256..."},
  "config_hash": "..."
}
```

## README restriction strategy

The competition README has a word/figure limit. Keep detailed methodology in `docs/` and link to it. Competition README should contain only:

- question;
- method;
- main finding;
- two strongest visuals/tables maximum;
- setup/reproduction commands;
- limitations;
- links to detailed docs.
