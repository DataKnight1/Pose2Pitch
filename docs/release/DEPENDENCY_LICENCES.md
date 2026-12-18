# Dependency licence review (P8-01) — 2026-10-11

The licences of everything the application installs or ships, read from package metadata
and the bundled licence files. It covers the checklist item "Dependency licence review" in
[release readiness](RELEASE_READINESS.md). The owner signs the review off (issue #6).

**Result:** every runtime dependency and vendored file is under a permissive licence (MIT,
BSD, Apache-2.0, ISC, HPND, PSF-2.0) or the SIL Open Font License. Two notes, neither an obstacle for an MIT project:

- `certifi` is MPL-2.0, a file-level copyleft. It is used unmodified as an installed
  package, so it imposes nothing on this project's code.
- NumPy wheels bundle the GCC Fortran runtime under GPL-3.0-or-later WITH
  GCC-exception-3.1. The exception permits use in software under any licence.

No strong-copyleft (GPL or AGPL) code is linked or shipped. Nothing here relicenses
SkillCorner data, which stays under SkillCorner's terms ([`NOTICE.md`](../../NOTICE.md)).

## Installed packages (`requirements.txt`, pinned)

Python package metadata for the candidate pins was refreshed on 2026-12-17. This does not replace owner sign-off.

| Package | Pinned | Licence |
|---|---|---|
| fastapi | 0.141.1 | MIT |
| starlette | 1.10.0 | BSD-3-Clause |
| uvicorn[standard] | 0.35.0 | BSD-3-Clause |
| duckdb | 1.3.2 | MIT |
| requests | 2.33.0 | Apache-2.0 |
| orjson | 3.11.1 | Apache-2.0 OR MIT |
| numpy | 2.3.3 | BSD-3-Clause (bundled components: BSD-3-Clause, MIT, Zlib, Apache-2.0; the wheel's GCC runtime: GPL-3.0-or-later WITH GCC-exception-3.1) |
| Pillow | 13.0.0 | MIT-CMU |
| pytest | 9.0.3 | MIT |
| httpx | 0.28.1 | BSD-3-Clause |

## Transitive runtime dependencies (not pinned; licences as installed)

| Package | Licence |
|---|---|
| click, idna, python-dotenv, websockets | BSD-3-Clause |
| pydantic, pydantic-core, annotated-doc, annotated-types, typing-inspection, anyio, h11, httptools, uvloop, watchfiles, pyyaml, urllib3, charset-normalizer | MIT (uvloop: MIT OR Apache-2.0) |
| typing-extensions | PSF-2.0 |
| certifi | MPL-2.0 |

## Development only (`requirements-dev.txt`)

| Package | Pinned | Licence |
|---|---|---|
| ruff | 0.6.9 | MIT |
| playwright | 1.56.0 | Apache-2.0 (the Chromium it downloads for tests is not shipped) |

## Shipped with the web client

| File | Licence | Licence file |
|---|---|---|
| `web/js/vendor/three.module.min.js`, `OrbitControls.js` (Three.js r169) | MIT | `web/js/vendor/LICENSE.three` |
| `web/js/vendor/lucide.min.js` (lucide 0.468.0) | ISC | `web/js/vendor/LICENSE.lucide` |
| `web/assets/fonts/archivo-latin.woff2` (`@fontsource-variable/archivo` 5.3.1, added 2026-12-12) | SIL OFL 1.1 | `web/assets/fonts/OFL.txt` |

## How it was produced

Licences come from the installed distributions' metadata (`License-Expression`, `License`
and classifiers; `importlib.metadata`). The transitive set is the dependency closure of
`requirements.txt`, including `uvicorn[standard]`. Transitive versions are not pinned
(release readiness, "Lockfiles committed"). Their licences are re-checked at the release
freeze.
