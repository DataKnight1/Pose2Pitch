"""Design tokens (ds_v1, docs/user-guide.md): WCAG contrast of text and analysis colours."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOKENS = (ROOT / "web" / "css" / "tokens.css").read_text(encoding="utf-8")


def token(name: str) -> str:
    """Hex value of a design token in `web/css/tokens.css` (asserts it is a 6-digit colour)."""
    match = re.search(rf"--{re.escape(name)}:\s*(#[0-9a-fA-F]{{6}})\s*;", TOKENS)
    assert match, f"--{name} must be a 6-digit hex colour"
    return match.group(1)


def luminance(hex_colour: str) -> float:
    """WCAG relative luminance of a hex colour."""
    channels = [int(hex_colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(a: str, b: str) -> float:
    """WCAG contrast ratio between two hex colours."""
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_text_tokens_meet_wcag_aa_on_every_surface():
    for surface in ("bg", "surface-1", "surface-2", "surface-3"):
        assert contrast(token("text"), token(surface)) >= 7, surface
        assert contrast(token("text-2"), token(surface)) >= 4.5, surface
        assert contrast(token("text-3"), token(surface)) >= 3.0, surface  # captions and secondary labels only


def test_documented_ratios_on_background_are_accurate():
    assert round(contrast(token("text"), token("bg")), 1) >= 15.6
    assert round(contrast(token("text-2"), token("bg")), 1) >= 8.6
    assert round(contrast(token("text-3"), token("bg")), 1) >= 5.1


def test_analysis_colours_are_distinct_and_visible_on_pitch_and_panels():
    semantic = ["observed", "xy", "pose", "feasible", "infeasible", "caution"]
    for name in semantic:
        for surface in ("bg", "surface-1", "turf-1"):
            assert contrast(token(name), token(surface)) >= 3.0, (name, surface)  # WCAG 1.4.11 graphics
    # Baseline and pose-conditioned layers must never be confused with each other.
    assert contrast(token("xy"), token("pose")) > 1.15
    assert token("xy") != token("pose") != token("feasible")
