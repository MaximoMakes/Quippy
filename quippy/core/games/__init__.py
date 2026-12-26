"""Quippy 7 previews. Keep the initial wire ID for saved rooms and queues."""

from .kitchen import UnderstaffedPreview
from .company import DisasterPreview
from .cinema import CinemaPreview

from .social import Doodle, Hive, Chaos
from .investigation import Alibi, Museum, Machine
from .market import Deals, Startup
from .performance import Chain
from .deception import Context, Bluff, Claims
from .broadcast import Press
from .party import CursedNews, PettyCourt, Mugshot

STUDIO_MODES = (
    Doodle,
    Hive,
    Chaos,
    Alibi,
    Museum,
    Machine,
    Deals,
    Startup,
    PettyCourt,
    Mugshot,
    Chain,
    Context,
    Bluff,
    Claims,
    CursedNews,
    Press,
)
FLAGSHIPS = (UnderstaffedPreview, DisasterPreview, CinemaPreview)
PREVIEW_MODES = {cls.mode_id: cls for cls in (*FLAGSHIPS, *STUDIO_MODES)}
PREVIEW_RULESET = "7.0-preview"
