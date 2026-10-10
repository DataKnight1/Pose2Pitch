# Data sources and runtime URLs

The downloader (`scripts/download_data.py`) is intentionally explicit and auditable.
Every URL is built at the **pinned revision** `<REV>` from `config/settings.json`
(`downloads.github_revision`), never at a moving branch. Verification evidence is
recorded per file in `data/raw/<MATCH_ID>/download_manifest.json`,
`artifacts/manifests/data_inventory.json` and the store's `source_files` table.

## Match metadata, dynamic events and phases

Pattern:

```text
https://raw.githubusercontent.com/SkillCorner/opendata/<REV>/data/matches/<MATCH_ID>/<FILE>
```

## Tracking (Git LFS)

The repository stores tracking as Git LFS objects. To retrieve the public object rather than the small pointer file, the downloader uses:

```text
https://media.githubusercontent.com/media/SkillCorner/opendata/<REV>/data/matches/<MATCH_ID>/<MATCH_ID>_tracking_extrapolated.jsonl
```

It verifies that the downloaded file is not a Git LFS pointer and that its SHA-256
matches the LFS oid in the pointer at `<REV>`.

## Full body pose

SkillCorner's repository documents that full pose archives are hosted on Hugging Face.
The downloader does not hard-code their URL. It reads `base_url`, the entry name,
size and SHA-256 from the upstream manifest at the pinned revision:

```text
https://raw.githubusercontent.com/SkillCorner/opendata/<REV>/data/bodypose/MANIFEST.json
<base_url>/<entry>        e.g. https://huggingface.co/datasets/SkillCorner/opendata-bodypose/resolve/main/raw/<MATCH_ID>.jsonl.zip
```

A verified copy of an archive can also be supplied with
`--pose-from MATCH=PATH_OR_URL`. It is accepted only if its size and SHA-256 match
the manifest. The official one-phase sample is fetched with `--pose-sample` into
`data/raw/bodypose_sample/`; it is for development only.

## Matches used

```text
1925299  Brisbane Roar vs Perth Glory
1996435  Sydney FC vs Adelaide United
```

No broadcast video is requested by the downloader.
