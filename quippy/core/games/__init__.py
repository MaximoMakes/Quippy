"""Opt-in original 7.0 designs, separate from legacy mode implementations."""
from .kitchen import UnderstaffedPreview
from .company import DisasterPreview
from .cinema import CinemaPreview

PREVIEW_MODES = {cls.mode_id: cls for cls in (UnderstaffedPreview, DisasterPreview, CinemaPreview)}
PREVIEW_RULESET = "7.0-preview"
