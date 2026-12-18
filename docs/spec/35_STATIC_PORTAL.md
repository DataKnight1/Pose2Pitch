# Static portal and private archive v1

## Open the portal

Install the project's pinned requirements in the active Python environment and run
`python scripts/build_portal.py`. Open the generated `portal-dist/index.html` in a recent
browser with gzip decompression, import maps and Web Crypto. The file works directly
from disk. No server, network connection or sign-in is required. Keep the licence notices
with the viewer when sharing it.

- **Play simulated match** opens two 12-second passages of 11-a-side play with
  overlapping period clocks. The fictional teams, movements and poses come from
  `scripts/portal_simulation.py` and are independent of competition observations.
  The builder applies the existing analytics to this temporary fixture. All
  replay measurements, uncertainty inputs, pass values and results in this mode
  describe the simulation. The model evidence section retains its separate
  aggregate research provenance. Never use demonstration records in experiments.
- **Models & evidence** shows existing public experiment results. The synthetic match
  supplies only the example UI. It is not research evidence.
- **Open match package** reads one or both local files. Choose **Library** to navigate
  saved moments or close the files. Reloading requires selecting them again.

## Match entry

The library remains on screen while the viewer reads the first tracking window.
The camera approaches the populated pitch from the side used by the final view.
The match clock holds the starting sample until the camera lands or the viewer
selects **Skip intro**. Reduced motion opens a paused match directly.
A 2D fallback or explicit linked moment bypasses the camera flight. The standalone
viewer uses a fixed viewport for entry, independent of the research server’s
scrollable cover.

## Private club badges

When opened directly from the project’s `portal-dist/index.html`, the viewer can
read the local badges prepared by `python scripts/prepare_assets.py` from
`web/assets/teams/<team_id>/logo.svg`. Only private packages use them. For a
copied viewer or GitHub Pages, choose **Add club logos** before opening the
matches, or drop the SVG files alongside the packages. Use the original
`<team name>_Logo.svg` filenames or `<team_id>.svg`. Selection takes priority
over prepared files. Logos are shown only as images, cleared on reload and
excluded from the match export, public build and offline cache. Missing or
unreadable images use the neutral badge. The demo always uses neutral badges.

Keep the public repository, Pages and releases free of match data, including
processed databases, replay packages and cache files. Share the synthetic demo,
reproduction scripts and aggregate research findings with SkillCorner credit.
The [organisers’ submission instructions](https://pretalx.pysport.org/analytics-cup-2/cfp)
exclude competition datasets. The [project rules](01_COMPETITION_RULES.md) also
exclude processed data and require approval for club marks in a submission.

## Export on a private machine

Use the full processed store and its derived tables from the [reproduction guide](15_REPRODUCIBILITY.md).
Run from the repository root. No web service is involved.

```powershell
python scripts/validate_data.py
python scripts/export_portal.py --match 1925299 --profile highlights --moment 1:1394900:51050
python scripts/export_portal.py --match 1996435 --profile highlights --moment 1:1394900:17231
python scripts/export_portal.py --match 1925299 --profile full
python scripts/export_portal.py --match 1996435 --profile full
```

Choose either profile for each match. Both contain the entire replay, spatial layers,
event list, reports and player profiles. Highlights picks opening engagements, measured
examples, related boards and the first few runs and defensive phases per half.
Full is the default and processes every listed engagement and Twin action start.
It can take hours. Neither profile samples every possible player and target combination
at every instant. Add repeatable `--moment PERIOD:TIMESTAMP_MS:PLAYER_ID[:TARGET_ID]`
arguments for particular views. The example selections are in the first half at 23:14.9.

Files are written under `data/processed` as `<match>-<profile>.p2p`. A successful
export replaces the same profile. Include any extra moments again when regenerating it.
Precomputed replay windows live under `data/cache/portal` for reuse across profiles.
Allow several GB of free space. A package contains sensitive unencrypted match data.
Keep it on trusted storage. Never put packages in the public build or a Git branch.
The browser retains no package in its offline cache. Its history may contain the selected
match, player and clock in a URL fragment. Avoid sharing these links publicly.

## Publish only the viewer

The [portal workflow](../../.github/workflows/portal.yml) runs in
[DataKnight1/Pose2Pitch](https://github.com/DataKnight1/Pose2Pitch).
It builds the simulation from a clean checkout in a temporary database.
The workflow accepts no match package. Only `index.html`, `licenses.txt` and
`sw.js` go into the viewer archive. Keep `portal-dist`, user-supplied artwork,
data files and caches out of Git.

### Download a build

Open **Actions → Pose2Pitch portal** in this repository. Select the latest
successful run on the desired branch and download **Pose2Pitch-viewer**
under **Artifacts**. Extract the archive and open `index.html`. This works
even when the repository has no Pages site. Changes to the viewer on
`feat/**` and `main` trigger a build.

### GitHub Pages

[Open the portal](https://dataknight1.github.io/Pose2Pitch/). Pages uses
**Settings → Pages → GitHub Actions** in this repository. Only `main`
can deploy to the `github-pages` environment. After the workflow has merged
through review, run **Pose2Pitch portal** on `main` or merge a viewer change
to update the site. Keep the environment policy restricted to `main`.
Verify the deployment URL and offline reload after each release.

The public build checks the simulation roster, replay participants, record
digests and match identifiers. Research summaries must omit individual
player, event and timestamp fields. Without a local experiment record the
viewer shows the available pitch models and marks missing results unavailable.

GitHub serves the shell and can log visits. Local match contents stay on the device.
The page blocks network data requests and uses local English voices only.
For sensitive use, prefer the self-contained file on a disconnected machine.

When the site shows **Available offline**, the service worker has cached the public
viewer at the current project path. Reopen that same URL without query parameters.
If the browser clears its site storage, revisit online or use the standalone copy.
To check the archive and the disconnected browser, install the project's browser test
dependencies and run `python -m pytest -q tests/test_portal.py tests/test_portal_browser.py`.

## Storage contract

The static build follows [ADR-0014](adr/0014-private-match-packages.md). Source
identifiers, half boundaries, confidence, missing values and versions are those
of the [API documents](23_API_CONTRACT.md). No new model or interpolation.

Each .p2p file starts with the eight ASCII bytes P2PFILE1, then independent gzip
members containing UTF-8 JSON. The trailing UTF-8 JSON index has version 1,
kind (private or demo), match_id, profile and records. Each record maps a logical
route or window key to [absolute byte offset, compressed bytes, uncompressed bytes,
SHA-256 of compressed bytes in hex]. A little-endian uint32 index size and the
eight ASCII bytes P2PINDEX end the file. Checksums detect corruption, not authorship.
Only open files generated locally from trusted inputs. Reject malformed, oversized
or missing entries without fetching any replacement.

Store tracking with measured pose in eight-second playback windows, pitch control
at its standard step, complete event lists, summaries, model records, player profiles,
episode boards and exact, period-aware action snapshots. Filter event pages and
pose observations locally. Retain the API's 240 ms pose guard and deduplicate only
overlapping window boundaries. The full profile exports all listed duels and Twin
action starts at the standard one-second horizon. A smaller highlights profile
includes a subset of those starts with full playback. A snapshot belongs to its
exported player, time and target. Never substitute another player or time silently.
Unexported parameter combinations require another export or the research server.

The reach/{window start} record contains rows of [playback clock, player ID,
centre x, centre y, radius] in metres. Use reach_xy_v1 with the calibrated
one-second settings and complete causal kinematics_v1 velocities. Omit a disk
when the velocity is unavailable. The exported player documents also include
the legacy reachability, space and vision responses for saved action samples.
Browser work is limited to selection, visual interpolation, sorting, formatting,
display totals, narration and rendering. Missing analytics remain unavailable.
