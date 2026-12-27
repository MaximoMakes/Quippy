"""GameMode interface and registry for extensible party game modes."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from .types import CommandResult, Phase, PlayerId, SpectatorId


class GameMode(ABC):
    mode_id: str
    display_name: str
    description: str
    min_players: int = 3
    max_players: int = 64

    @abstractmethod
    def get_phase(self) -> Phase: ...

    @abstractmethod
    def tick(self) -> list[dict[str, Any]]: ...

    @abstractmethod
    def handle_player_command(
        self, player_id: PlayerId, cmd_type: str, payload: dict[str, Any]
    ) -> CommandResult: ...

    @abstractmethod
    def handle_spectator_command(
        self, spectator_id: SpectatorId, cmd_type: str, payload: dict[str, Any]
    ) -> CommandResult: ...

    @abstractmethod
    def handle_host_command(
        self, actor_id: str, cmd_type: str, payload: dict[str, Any]
    ) -> CommandResult: ...

    @abstractmethod
    def project_for_player(self, player_id: PlayerId) -> dict[str, Any]: ...

    @abstractmethod
    def project_for_spectator(self, spectator_id: SpectatorId) -> dict[str, Any]: ...

    @abstractmethod
    def project_for_presentation(self) -> dict[str, Any]: ...

    @abstractmethod
    def project_for_host(self) -> dict[str, Any]: ...


class ModeRegistry:
    def __init__(self) -> None:
        self._modes: dict[str, type[GameMode]] = {}
        self._previews: dict[str, type[GameMode]] = {}

    def register(self, mode_cls: type[GameMode]) -> None:
        self._modes[mode_cls.mode_id] = mode_cls

    def register_preview(self, mode_cls: type[GameMode]) -> None:
        if mode_cls.mode_id not in self._modes:
            raise ValueError("Preview requires an existing mode")
        self._previews[mode_cls.mode_id] = mode_cls

    def get(self, mode_id: str, ruleset: str = "original") -> type[GameMode] | None:
        if ruleset == "original":
            return self._modes.get(mode_id)
        if ruleset == "7.0-preview":
            return self._previews.get(mode_id)
        return None

    def list_modes(self) -> list[dict[str, Any]]:
        return [
            {
                "id": cls.mode_id,
                "name": self._previews.get(cls.mode_id, cls).display_name,
                "description": self._previews.get(cls.mode_id, cls).description,
                "min_players": cls.min_players,
                "max_players": cls.max_players,
                "rulesets": [{"id": "original", "name": "Original rules", "min_players": cls.min_players, "max_players": cls.max_players}] + ([
                    {"id": "7.0-preview", "name": "7.0 Preview", "description": self._previews[cls.mode_id].description,
                     "duration": self._previews[cls.mode_id].duration,
                     "min_players": self._previews[cls.mode_id].min_players, "max_players": self._previews[cls.mode_id].max_players}
                ] if cls.mode_id in self._previews else []),
            }
            for cls in self._modes.values()
        ]
