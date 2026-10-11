# SkillCorner Native Readers

Unmodified standalone copies of `viz_tools/Dynamic_Events_Explorer.html` and
`viz_tools/SkillCorner_Tracking_Viewer.html` from SkillCorner/opendata, with that
repository's MIT `LICENSE` (Copyright 2020 SkillCorner). Verified 2026-10-10: all
three files are byte-identical (same git blob ids) to the upstream files at the
pinned revision `4340d274572876239c154c90bc507a9b3250a656`
(`config/settings.json`); `tests/test_readers.py` keeps them identical. No match
data is bundled. Integration lives in ../js/readers.js; see docs/spec/29_SKILLCORNER_READERS.md.

Tracking Viewer accepts match JSON and tracking JSONL. Dynamic Events Explorer
accepts dynamic-events CSV (not the separate phases-of-play CSV).
