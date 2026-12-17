# ADR-0011 · One match page with model layers

- Status: Accepted
- Date: 2026-12-12
- Owner: DataKnight1

## Context

The introduction, the findings and the 3D replay were separate pages with separate art.
Models opened in panels or other pages, away from the moving match. The owner asked for
one page: a cover that flies into the match while scrolling, models chosen from a side
menu and drawn on the pitch, live data during play, and a visible signal on the body when
a player performs a risky action.

## Decision

**One page.** `#/insights` and `#/arena` are two places on one page. The scroll position
moves the camera from outside the stadium to the pitch, and the findings follow below. The
real match is the opening image. The painted cover, its particle figure and their
renderers are removed. Studio, Twin, Lab and Data stay separate pages in the same
navigation.

**Layers.** Expected threat and space control replace the grass, as flat squares or as
moving 3D columns. The address keeps the chosen layer. Definitions are in
[spec 34](../34_MATCH_LAYERS.md).

**Body load.** A rule marks braking, cutting, sprinting and landing on a hand, and colours
the limb that carries the action. It is called a *potential-risk action*. The project rule
against injury claims (AGENTS.md §2.8) now allows this one signal under conditions: it is
deterministic and versioned, it is labelled experimental, and every place that shows it
says that it does not predict an injury. Injury probabilities, risk scores for a person
and diagnoses remain out of scope, because the data has no injury records.

**Live data.** The server sends one dated list per match. The browser adds it up to the
playhead. There is no streaming connection, and no number from the future is shown.

**Cost.** Whole-match documents are computed once per processed store, in the background
when the server starts. Pitch control is requested in 8 s windows ahead of the playhead.

## Alternatives considered

- A trained injury model: not possible without injury records.
- A published expected-threat grid: it is outside football data, which the competition
  does not allow.
- Streaming live data from the server: more moving parts for a recorded match.
- Keeping the painted scenes as a fallback: without WebGL the page shows the 2D map instead.

## Consequences

The first page downloads no large images and starts the match in the background. The 3D
view pauses when it is off screen and lowers its resolution on computers that draw slowly.
Two matches are a small sample for the threat surface. The body-load thresholds still need
review by a practitioner.

## Evidence

Spec 34, `tests/test_match_page_browser.py`, `scripts/verify_arena.py` and the P9-14 entry
in the [delivery record](../../../delivery/EXECUTION_RECORD.md).

## Competition impact

No new data source. One added font, Archivo, under the SIL Open Font License 1.1.

## Amendment (2026-12-13)

The navigation now has four entries. Studio is called Duels; Defensive Twin, the
full-match replay and the Data Explorer sit under Research with a shared tab bar. The
match page draws two more models into the 3D scene, pass threat and one-second reach,
and states the evidence level of every model from `model_register_v1` (spec 34). On a tall screen (width
below 0.8 of the free height) the default camera stands behind a goal, so the pitch fills a
phone held upright. The Research tab bar replaces the Lab's own section links and the
Twin's Data tab.
