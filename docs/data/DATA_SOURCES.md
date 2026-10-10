# Data sources and runtime URLs

The downloader is intentionally explicit and auditable.

## Match metadata, dynamic events and phases

Pattern:

```text
https://raw.githubusercontent.com/SkillCorner/opendata/master/data/matches/<MATCH_ID>/<FILE>
```

## Tracking (Git LFS)

The repository stores tracking as Git LFS objects. To retrieve the public object rather than the small pointer file, the downloader uses:

```text
https://media.githubusercontent.com/media/SkillCorner/opendata/master/data/matches/<MATCH_ID>/<MATCH_ID>_tracking_extrapolated.jsonl
```

It verifies that the downloaded file is not a Git LFS pointer.

## Full body pose

SkillCorner's repository documents that full pose archives are hosted on Hugging Face:

```text
https://huggingface.co/datasets/SkillCorner/opendata-bodypose/resolve/main/raw/<MATCH_ID>.jsonl.zip
```

## Matches used

```text
1925299  Brisbane Roar vs Perth Glory
1996435  Sydney FC vs Adelaide United
```

No broadcast video is requested by the downloader.
