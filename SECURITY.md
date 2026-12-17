# Security policy

## Reporting a vulnerability

Report privately through GitHub: **Security → Report a vulnerability**
(https://github.com/DataKnight1/Pose2Pitch/security/advisories/new). Please do not open
a public issue. Include the affected file or endpoint, the steps to reproduce and the
impact.

## Scope

Pose2Pitch is a local analysis application:

- the server binds to `127.0.0.1` by default and has no authentication, so do not expose
  it to a network;
- the API reads only the configured matches and a fixed set of source files, with
  validated parameters and no arbitrary path access (`docs/spec/23_API_CONTRACT.md`);
- no secrets are needed, and none may be committed: `tools/repo_hygiene.py` and
  `tools/release_check.py` scan the tree and the full history in CI;
- direct dependencies are pinned. Dependabot settings require repository-owner verification.
  The CodeQL workflow currently skips while the repository is private.

Supported version: the latest commit on `main`.
