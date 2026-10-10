# Artifacts

Generated outputs that are **committed because something cites them as evidence**:
a task in `delivery/tasks.json`, the execution record, a specification or an audit.
Anything else that the scripts write here stays local. Verification screenshots are
gitignored by default; commit one with `git add -f` only when a document cites it.
Experiment results do not live here; they live in `experiments/<id>/` (spec 11).

| Path | Produced by | Cited by |
|---|---|---|
| `manifests/data_inventory.json` | `scripts/download_data.py` (rewritten on every run) | P1-02; README; spec 07 |
| `audit/source_audit.json` | `scripts/audit_sources.py` | P1-01 |
| `audit/pose_retention_full_audit.json`, `audit/pose_retention_sample_audit.json` | `scripts/audit_pose_retention.py --report …` | P1-03 (the default `--report` is `audit/pose_retention_audit.json`) |
| `reports/<match_id>/post_match_report.{json,md}` | `scripts/build_reports.py` | P7-01; spec 27 |
| `ui/period-clock-report.json`, `ui/period-clock-2h.png` | `scripts/verify_period_clock.py` | P1-04; ADR-0004 |
| `ui/analysis-report.json`, `ui/analysis-{reach,space,vision,options}.png` | `scripts/verify_analysis.py` | P5-03; UX audit ("before" state) |
| `ui/workspace-{match,metrics}-1440.png`, `ui/workspace-*-375.png` | `scripts/verify_workspace.py` (initial release) | UX audit ("before" state) |
| `ui/readiness-labels.png` | one-off Playwright check of the release labels | P8-01; release readiness |
| `ui/ux_v2/report.json`, `ui/ux_v2/*.png` | `scripts/verify_ux.py` | P5-04; UX audit ("after" state); human evaluation protocol |
| `ui/ux_v2/legacy-checks.json` | legacy `verify_*.py` re-run against the Research Lab | P5-04 |

Rules:

- No competition data. Reports and audits contain counts, hashes and derived
  summaries only (`tools/repo_hygiene.py`).
- A generated file is committed when it is cited, and removed when nothing cites it
  any more. Superseded outputs remain in Git history.
- Regenerating cited evidence on a dirty tree, or from a partial store, does not
  replace the committed version unless the citing document is updated with it.
