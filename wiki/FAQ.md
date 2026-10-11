# Frequently asked questions

## The project

**What is Pose2Pitch, and what is Defensive Twin?**
Pose2Pitch is the product: a local web app for football defensive analysis. Defensive
Twin is its research engine, made up of the pipeline, the store, the models and the
experiments. Both serve one question: what does 3D body pose add beyond XY tracking?
See [Home](Home) and [Research and results](Research-and-Results).

**Which data does it use?**
Only the SkillCorner competition data: the two pose-enabled Open Data matches `1925299`
and `1996435` (tracking, Dynamic Events, phases of play and body pose). There is no
broadcast video, no external tracking or event data and no scraped information
([AGENTS.md](https://github.com/DataKnight1/Pose2Pitch/blob/main/AGENTS.md) section 1).
Every number in the app traces back to those files ([Data and lineage](Data-and-Lineage)).

**Why only two matches?**
They are the two matches the competition provides with body pose. Every model is
trained on one match and tested on the other, so each result is a held-out result on a
small sample. The wording of every finding reflects that.

**Can I add another match?**
Not within the competition rules. The app reads only the matches configured in
[`config/settings.json`](https://github.com/DataKnight1/Pose2Pitch/blob/main/config/settings.json),
and every API route rejects any other id.

## Reading the results

**Does pose show what a player sees, or how aware they are?**
No. The pass-choice experiment shows that the ball carrier's head direction is a strong
predictive cue for the pass target. It appears late: in an exploratory follow-up, about
82–84 % of the gain remains 0.5 s before release, a third at 1.0 s and a tenth at 1.5 s.
The owner's accepted interpretation (task P3-06) is a predictive late cue, **not**
evidence of awareness or perception. "Visual access" is a geometric
estimate of what lies inside a field of view; it is not observed gaze
([Metrics reference](Metrics-Reference)).

**Is the Defensive Readiness Score validated?**
No. DRS is an EXPERIMENTAL heuristic with seed weights, and no empirical evaluation of
it exists yet. Its confidence is reported next to the score and never weighted into it
([Metrics reference](Metrics-Reference#drs-v03)).

**What does "tested" mean on a task or a metric?**
That the software tests pass. It never means the result is scientifically valid. A
finding counts as evidence only when a pre-registered experiment says so
([Experiments](Experiments)).

**Why are some values blank or "unavailable"?**
Missing data stays missing. Pose exists only for players the camera detected. Joints
whose uncertainty (`p90_mae_cm`) fails the quality gate are not used, and body facing is
left unresolved when its signals disagree. The app never fills a gap to make a picture
look complete ([Data dictionary](Data-Dictionary#null-behaviour)).

**Why is a player's facing sometimes "unresolved"?**
A shoulder or hip line gives the body's axis, but not which way is forward: the 180°
ambiguity. `facing_v2` picks a direction only when at least two independent signals
agree ([Decisions](Decisions), ADR-0005).

**Which way is up on the pitch?**
Every 2D view draws SkillCorner coordinates in metres from the pitch centre, with +x to
the right and +y up, so a player is on the same side in every view. The 3D view uses the
same orientation.

**Is the physical demand review a medical or injury tool?**
No. It is a demonstration triage layer for reviewing clips, and its flags are prompts,
not findings. The project makes no medical, injury-risk or diagnostic claims.

## Running it

**My store fails validation after updating the code. What do I do?**
Run the launcher or `python scripts/process_data.py` again. A match stored by an older
pipeline, or from a different pose file, is rebuilt automatically. Then run
`python scripts/materialize_features.py`. Details are in [Troubleshooting](Troubleshooting).

**Where are the player photos and club logos?**
They are optional, supplied locally by you, never committed and never used in any
analysis. Without them the app uses neutral fallbacks
([quick start](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/development/QUICKSTART.md)).

**Do I need an API key or an account?**
No. The data download needs no secret, and the app runs on `127.0.0.1` without
authentication. Do not expose it to a network
([security policy](https://github.com/DataKnight1/Pose2Pitch/blob/main/SECURITY.md)).

## Contributing

**Why are pull requests merged with merge commits only?**
Experiment records cite exact commit hashes as evidence. Squash or rebase merges would
leave those commits unreachable from `main` ([CI/CD](CI-CD)).

**Can I edit this wiki on GitHub?**
Edit the [`wiki/` folder](https://github.com/DataKnight1/Pose2Pitch/tree/main/wiki)
in a pull request instead. The `wiki` workflow republishes it from `main`, and that
overwrites any edits made directly on GitHub.

**Can I change a metric or a pre-registered experiment?**
A metric change needs a new version and experiment evidence. A pre-registration is never
edited after results exist; you create a new experiment version instead
([Metrics reference](Metrics-Reference#how-versions-change), [Experiments](Experiments)).

**How do I report a security problem?**
Privately, through a security advisory, as the
[security policy](https://github.com/DataKnight1/Pose2Pitch/blob/main/SECURITY.md)
describes. Never in a public issue.
