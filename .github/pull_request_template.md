<!-- See docs/development.md. Delete lines that do not apply. -->

## Summary

<!-- What changes and why, in a few sentences. -->

## Changes

-

## Scientific and data impact

<!-- Write "none" where nothing changes. -->

- Metric or model versions:
- Experiments (new version, rerun):
- Data contracts, API responses or UI lineage:

## Verification

<!-- Exact commands and their results, and what was not run (and why). -->

```text
python -m pytest -q
ruff format --check . && ruff check .
python tools/check_docs.py
python tools/repo_hygiene.py
```

## Checklist

- [ ] Uses only the configured SkillCorner competition data; no raw data, pose archives, stores, secrets or prohibited assets committed
- [ ] Missing pose stays missing; pose uncertainty and facing ambiguity are handled
- [ ] Docs and tests change together with any contract, API or metric change
- [ ] Claims do not exceed the evidence (docs/research.md)
- [ ] CI is green on the latest commit
