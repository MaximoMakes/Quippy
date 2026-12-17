"""Game modifiers with declared compatibility and rule validation (Phase 9)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class ModifierSpec:
    id: str
    name: str
    description: str
    compatible_modes: tuple[str, ...]
    conflicts_with: tuple[str, ...] = ()
    answer_time_override_ms: int | None = None


MODIFIERS: dict[str, ModifierSpec] = {
    "speedrun": ModifierSpec(
        id="speedrun",
        name="Speedrun",
        description="Ten seconds to answer, with accessible host pause/extend support.",
        compatible_modes=("classic", "the_defendant", "terrible_investments", "breaking_news"),
        answer_time_override_ms=10_000,
    ),
    "one_word": ModifierSpec(
        id="one_word",
        name="One Word",
        description="Answers must contain exactly one word.",
        compatible_modes=("classic", "certified_liar"),
        conflicts_with=("exactly_five", "corporate_speak"),
    ),
    "exactly_five": ModifierSpec(
        id="exactly_five",
        name="Exactly Five",
        description="Answers must contain exactly five words.",
        compatible_modes=("classic", "breaking_news", "absolute_cinema"),
        conflicts_with=("one_word",),
    ),
    "corporate_speak": ModifierSpec(
        id="corporate_speak",
        name="Corporate Speak",
        description="Write your answer in absurd corporate jargon.",
        compatible_modes=("classic", "terrible_investments", "breaking_news"),
        conflicts_with=("one_word",),
    ),
    "opposite_day": ModifierSpec(
        id="opposite_day",
        name="Opposite Day",
        description="Least popular eligible answer wins under announced rules.",
        compatible_modes=("classic",),
        conflicts_with=("high_stakes",),
    ),
    "double_trouble": ModifierSpec(
        id="double_trouble",
        name="Double Trouble",
        description="Two players collaborate on one prompt.",
        compatible_modes=("classic", "terrible_investments"),
    ),
    "plot_twist": ModifierSpec(
        id="plot_twist",
        name="Plot Twist",
        description="A mid-round constraint twists the prompt.",
        compatible_modes=("classic", "the_defendant", "absolute_cinema"),
    ),
    "high_stakes": ModifierSpec(
        id="high_stakes",
        name="High Stakes",
        description="Wager fictional game points before a matchup.",
        compatible_modes=("classic",),
        conflicts_with=("opposite_day",),
    ),
    "mystery_writer": ModifierSpec(
        id="mystery_writer",
        name="Mystery Writer",
        description="Authors remain anonymous until the final scoreboard.",
        compatible_modes=("classic", "absolute_cinema", "doodle_duel"),
    ),
    "redemption": ModifierSpec(
        id="redemption",
        name="Redemption",
        description="Lower-ranked players receive a 1.5x catch-up multiplier.",
        compatible_modes=("classic", "certified_liar", "terrible_investments"),
    ),
    "sudden_death": ModifierSpec(
        id="sudden_death",
        name="Sudden Death",
        description="Tied leaders compete in a final tie-breaker prompt.",
        compatible_modes=("classic", "certified_liar"),
    ),
}


def validate_modifier_selection(mode_id: str, selected_ids: list[str]) -> tuple[bool, str | None]:
    seen: set[str] = set()
    for mid in selected_ids:
        spec = MODIFIERS.get(mid)
        if not spec:
            return False, f"Unknown modifier: {mid}"
        if mode_id == "player_prompts":
            compatible_mode = "classic"
        else:
            compatible_mode = mode_id
        if compatible_mode != "absolute_chaos" and compatible_mode not in spec.compatible_modes:
            return False, f"Modifier '{spec.name}' is not compatible with {mode_id}."
        for conflict in spec.conflicts_with:
            if conflict in seen:
                return False, f"Modifier '{spec.name}' conflicts with '{MODIFIERS[conflict].name}'."
        seen.add(mid)
    return True, None


def validate_answer_for_modifiers(text: str, active_modifiers: list[str]) -> tuple[bool, str | None]:
    words = [w for w in text.strip().split() if w]
    if "one_word" in active_modifiers and len(words) != 1:
        return False, "One Word modifier active: answer must be exactly 1 word."
    if "exactly_five" in active_modifiers and len(words) != 5:
        return False, f"Exactly Five modifier active: answer must be 5 words (got {len(words)})."
    return True, None
