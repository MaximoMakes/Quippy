"""Opt-in original 7.0 designs, separate from legacy mode implementations."""
from .kitchen import UnderstaffedPreview
from .company import DisasterPreview
from .cinema import CinemaPreview

PREVIEW_MODES = {cls.mode_id: cls for cls in (UnderstaffedPreview, DisasterPreview, CinemaPreview)}
PREVIEW_RULESET = "7.0-preview"

from .social import DoodlePreview, HivePreview, ChaosPreview, ImpostorPreview
from .strategy import LooseEndsPreview, BlackBoxPreview, DealRoomPreview, InvestmentPreview
from .performance import CourtPreview, DefendantPreview, ContextPreview, ChainPreview, NewsPreview
from .deception import BreakingPreview, LiarPreview, BluffPreview

PREVIEW_MODES.update({cls.mode_id:cls for cls in (
    DoodlePreview,HivePreview,ChaosPreview,ImpostorPreview,LooseEndsPreview,BlackBoxPreview,
    DealRoomPreview,InvestmentPreview,CourtPreview,DefendantPreview,ContextPreview,ChainPreview,
    NewsPreview,BreakingPreview,LiarPreview,BluffPreview,
)})
